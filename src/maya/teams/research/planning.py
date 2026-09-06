"""
Research Manager: build ``search_tasks`` from variants and tags.

Each Searcher uses **anchor tags** (persistent scope on every task) plus **angle tags**
(variant-specific emphasis). Queries combine anchor terms, angle terms, and variant keywords.
"""

from __future__ import annotations

import math

from maya.config import (
    get_broad_tag_search_max_terms,
    get_broad_tag_search_task_count,
    get_max_results_per_task,
    get_max_search_query_chars,
    get_max_search_tasks,
    get_max_search_terms_per_task,
    get_mcp_tool_search,
    get_recall_search_results_limit,
    get_search_anchor_tag_count,
    get_search_angle_tags_per_task,
)
from maya.teams.research.arxiv_query import build_arxiv_search_query_for_task
from maya.teams.research.mcp.search import build_mcp_args_for_search
from maya.teams.research.search_keywords import extract_search_keywords
from maya.teams.research.schemas.types import PromptVariant, SearchTask, Tag


def _tag_by_id(tags: list[Tag]) -> dict[str, Tag]:
    return {t["id"]: t for t in tags}


def _merge_tag_lists(*groups: list[Tag]) -> list[Tag]:
    """Merge tag lists preserving order, dedupe by id."""

    out: list[Tag] = []
    seen: set[str] = set()
    for group in groups:
        for tag in group:
            tid = tag.get("id")
            if tid and tid not in seen:
                seen.add(tid)
                out.append(tag)
    return out


def _pick_anchor_tags(tags: list[Tag], *, max_count: int | None = None) -> list[Tag]:
    """
    Tags that every Searcher keeps to narrow scope (not split across variants).
    """

    if not tags:
        return []
    if len(tags) <= 2:
        return list(tags)

    target = max_count if max_count is not None else get_search_anchor_tag_count()
    target = min(target, len(tags) - 1) if len(tags) > 2 else len(tags)
    target = max(2, target)

    def score(tag: Tag) -> int:
        # Field-agnostic: richer tags (more search terms, a description) make
        # better persistent anchors than tags matching a hardcoded keyword list.
        terms = len(tag.get("search_terms") or [])
        has_desc = 1 if (tag.get("description") or "").strip() else 0
        return terms * 2 + has_desc

    ranked = sorted(tags, key=score, reverse=True)
    return ranked[:target]


def _angle_tags_for_variant(
    angle_pool: list[Tag],
    variant_index: int,
    *,
    count: int | None = None,
) -> list[Tag]:
    """Rotate angle tags so each variant emphasizes different labels."""

    if not angle_pool:
        return []
    n = count if count is not None else get_search_angle_tags_per_task()
    n = min(n, len(angle_pool))
    start = (variant_index * n) % len(angle_pool)
    return [angle_pool[(start + i) % len(angle_pool)] for i in range(n)]


def _split_tags_into_groups(tags: list[Tag], num_groups: int) -> list[list[Tag]]:
    """Split angle tags into groups (anchor tags are added separately to each task)."""

    if num_groups < 1:
        num_groups = 1
    if not tags:
        return []

    num_groups = min(num_groups, len(tags))
    base_size = len(tags) // num_groups
    remainder = len(tags) % num_groups

    groups: list[list[Tag]] = []
    index = 0
    for group_index in range(num_groups):
        size = base_size + (1 if group_index < remainder else 0)
        groups.append(tags[index : index + size])
        index += size
    return groups


def _initial_angle_group_count(angle_tag_count: int) -> int:
    """About two angle tags per group when using variant × groups layout."""

    if angle_tag_count < 1:
        return 1
    return max(1, math.ceil(angle_tag_count / 2))


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).strip()


def _collect_tag_terms(
    tag_group: list[Tag],
    *,
    cap: int,
    group_index: int = 0,
    variant_index: int = 0,
) -> list[str]:
    if not tag_group or cap < 1:
        return []

    seen: set[str] = set()
    ordered: list[str] = []
    raw: list[str] = []
    rotate = variant_index % max(1, len(tag_group))
    rotated_tags = tag_group[rotate:] + tag_group[:rotate]
    for tag in rotated_tags:
        for term in tag.get("search_terms") or []:
            t = str(term).strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                raw.append(t)
    if group_index % 3 == 2:
        raw.sort(key=lambda s: (-len(s), s.lower()))
    else:
        raw.sort(key=len)
        if group_index % 2 == 1:
            raw = list(reversed(raw))
    for t in raw:
        if len(ordered) >= cap:
            break
        ordered.append(t)
    return ordered


def _tag_labels(tag_group: list[Tag]) -> list[str]:
    return [str(t.get("label") or t.get("id") or "").strip() for t in tag_group if t]


def _normalize_query_from_terms(
    terms: list[str],
    *,
    user_prompt: str = "",
) -> str:
    """Join planned search terms into a bounded query string."""

    max_chars = get_max_search_query_chars()
    max_terms = get_max_search_terms_per_task()
    parts: list[str] = []
    seen: set[str] = set()
    for term in terms:
        if len(parts) >= max_terms:
            break
        t = term.strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            parts.append(t)
    if len(parts) < 2 and user_prompt:
        for kw in extract_search_keywords(user_prompt, max_terms=max_terms - len(parts)):
            if kw.lower() not in seen:
                seen.add(kw.lower())
                parts.append(kw)
    query = " ".join(parts).strip()
    if len(query) > max_chars:
        query = query[:max_chars].rsplit(" ", 1)[0].strip()
    return query


def _build_search_goal(
    variant: PromptVariant,
    task_tags: list[Tag],
    user_prompt: str,
    *,
    anchor_tags: list[Tag],
    angle_tags: list[Tag],
    group_index: int,
    num_groups: int,
) -> str:
    variant_label = (variant.get("label") or variant.get("id") or "interpretation").strip()
    interp = _truncate_words((variant.get("interpretation_text") or "").strip(), 24)
    anchor_names = _tag_labels(anchor_tags)
    angle_names = _tag_labels(angle_tags)
    anchor_phrase = ", ".join(anchor_names) if anchor_names else "core tags"
    angle_phrase = ", ".join(angle_names) if angle_names else "—"

    if num_groups > 1:
        angle_part = f"Angle {group_index + 1}/{num_groups}: {angle_phrase}."
    else:
        angle_part = f"This search emphasizes: {angle_phrase}."

    prompt_snippet = _truncate_words(user_prompt.strip(), 12)
    parts = [f'Interpretation "{variant_label}"']
    if interp:
        parts.append(f"({interp})")
    parts.append(f"Always scope (all searchers): {anchor_phrase}.")
    parts.append(angle_part)
    if prompt_snippet:
        parts.append(f"Find papers relevant to: {prompt_snippet}.")
    return " ".join(parts)


def _build_query(
    variant: PromptVariant,
    anchor_tags: list[Tag],
    angle_tags: list[Tag],
    user_prompt: str,
    *,
    group_index: int = 0,
    variant_index: int = 0,
    explicit_terms: list[str] | None = None,
) -> str:
    """Build query: anchor terms first, then variant keywords, then angle terms."""

    if explicit_terms:
        return _normalize_query_from_terms(explicit_terms, user_prompt=user_prompt)

    max_terms = get_max_search_terms_per_task()
    anchor_cap = max(2, (max_terms + 1) // 2)
    angle_cap = max(2, max_terms - anchor_cap)

    def _add_unique(parts: list[str], terms: list[str]) -> None:
        for term in terms:
            if len(parts) >= max_terms:
                return
            if term.lower() not in {p.lower() for p in parts}:
                parts.append(term)

    variant_text = variant.get("interpretation_text", "").strip()
    variant_kws = extract_search_keywords(variant_text, max_terms=max_terms)
    user_kws = extract_search_keywords(user_prompt, max_terms=max_terms)

    parts: list[str] = []
    _add_unique(
        parts,
        _collect_tag_terms(
            anchor_tags,
            cap=anchor_cap,
            group_index=0,
            variant_index=0,
        ),
    )
    _add_unique(parts, variant_kws)
    _add_unique(
        parts,
        _collect_tag_terms(
            angle_tags,
            cap=angle_cap,
            group_index=group_index,
            variant_index=variant_index,
        ),
    )
    if len(parts) < max(3, max_terms // 2):
        _add_unique(parts, user_kws[: max(2, max_terms - len(parts))])

    return _normalize_query_from_terms(parts, user_prompt="")


def _safe_task_suffix(variant_id: str, group_index: int) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in variant_id)
    return f"{safe}_{group_index}"


def _append_task(
    tasks: list[SearchTask],
    *,
    variant: PromptVariant,
    variant_index: int,
    group_index: int,
    anchor_tags: list[Tag],
    angle_tags: list[Tag],
    user_prompt: str,
    limit: int,
    mcp_tool: str,
    explicit_terms: list[str] | None = None,
    explicit_goal: str | None = None,
    num_groups: int = 1,
) -> None:
    task_tags = _merge_tag_lists(anchor_tags, angle_tags)
    variant_id = variant["id"]
    variant_label = (variant.get("label") or variant_id).strip()
    query = _build_query(
        variant,
        anchor_tags,
        angle_tags,
        user_prompt,
        group_index=group_index,
        variant_index=variant_index,
        explicit_terms=explicit_terms,
    )
    goal = explicit_goal or _build_search_goal(
        variant,
        task_tags,
        user_prompt,
        anchor_tags=anchor_tags,
        angle_tags=angle_tags,
        group_index=group_index,
        num_groups=num_groups,
    )
    tag_ids = [t["id"] for t in task_tags]
    arxiv_sq = build_arxiv_search_query_for_task(
        anchor_tags=anchor_tags,
        angle_tags=angle_tags,
        variant=variant,
        user_prompt=user_prompt,
    )
    task: SearchTask = {
        "task_id": f"st_{_safe_task_suffix(variant_id, group_index)}",
        "variant_id": variant_id,
        "variant_label": variant_label,
        "tag_ids": tag_ids,
        "anchor_tag_ids": [t["id"] for t in anchor_tags],
        "angle_tag_ids": [t["id"] for t in angle_tags],
        "tag_labels": _tag_labels(task_tags),
        "anchor_tag_labels": _tag_labels(anchor_tags),
        "angle_tag_labels": _tag_labels(angle_tags),
        "goal": goal,
        "query": query,
        "arxiv_search_query": arxiv_sq,
        "limit": limit,
        "mcp_tool": mcp_tool,
        "search_strategy": "focused",
        "mcp_args": build_mcp_args_for_search(
            query, tag_ids, limit, arxiv_search_query=arxiv_sq
        ),
    }
    tasks.append(task)


def plan_search_tasks(
    selected_variants: list[PromptVariant],
    tags: list[Tag],
    user_prompt: str,
    *,
    max_results_per_task: int | None = None,
    max_search_tasks: int | None = None,
) -> list[SearchTask]:
    """
    Plan parallel MCP search tasks.

    Every task includes the same **anchor** tags; **angle** tags differ per variant or group.
    """

    if not selected_variants:
        raise ValueError("plan_search_tasks requires at least one selected variant")
    if not tags:
        raise ValueError("plan_search_tasks requires at least one tag")

    limit = max_results_per_task if max_results_per_task is not None else get_max_results_per_task()
    cap = max_search_tasks if max_search_tasks is not None else get_max_search_tasks()
    mcp_tool = get_mcp_tool_search()

    variant_count = len(selected_variants)
    if variant_count == 1 and len(tags) >= 4:
        anchor_tags = _pick_anchor_tags(
            tags, max_count=min(get_search_anchor_tag_count(), len(tags) // 2)
        )
    else:
        anchor_tags = _pick_anchor_tags(tags)
    anchor_ids = {t["id"] for t in anchor_tags}
    angle_pool = [t for t in tags if t.get("id") not in anchor_ids]

    tasks: list[SearchTask] = []

    if variant_count >= 2:
        for variant_index, variant in enumerate(selected_variants):
            angle_tags = _angle_tags_for_variant(angle_pool, variant_index)
            _append_task(
                tasks,
                variant=variant,
                variant_index=variant_index,
                group_index=0,
                anchor_tags=anchor_tags,
                angle_tags=angle_tags,
                user_prompt=user_prompt,
                limit=limit,
                mcp_tool=mcp_tool,
                num_groups=1,
            )
    else:
        variant = selected_variants[0]
        if not angle_pool:
            _append_task(
                tasks,
                variant=variant,
                variant_index=0,
                group_index=0,
                anchor_tags=anchor_tags,
                angle_tags=[],
                user_prompt=user_prompt,
                limit=limit,
                mcp_tool=mcp_tool,
                num_groups=1,
            )
        else:
            num_groups = min(cap, max(1, len(angle_pool)))
            if len(angle_pool) >= 2 and cap >= 2:
                num_groups = max(num_groups, min(len(angle_pool), cap, 2))
            angle_groups = _split_tags_into_groups(angle_pool, num_groups)
            for group_index, angle_tags in enumerate(angle_groups):
                _append_task(
                    tasks,
                    variant=variant,
                    variant_index=0,
                    group_index=group_index,
                    anchor_tags=anchor_tags,
                    angle_tags=angle_tags,
                    user_prompt=user_prompt,
                    limit=limit,
                    mcp_tool=mcp_tool,
                    num_groups=len(angle_groups),
                )

    if len(tasks) > cap:
        tasks = tasks[:cap]

    return tasks


def _distribute_tags_round_robin(tags: list[Tag], num_groups: int) -> list[list[Tag]]:
    """Spread tags across broad-search tasks."""

    if num_groups < 1 or not tags:
        return []
    groups: list[list[Tag]] = [[] for _ in range(num_groups)]
    for index, tag in enumerate(tags):
        groups[index % num_groups].append(tag)
    return [group for group in groups if group]


_BROAD_METHODOLOGY_TERMS: list[list[str]] = [
    ["systematic review", "literature review"],
    ["scoping review", "systematic literature review"],
    ["bibliometric", "systematic review"],
    ["generative AI", "literature review"],
]


def _rq_terms_for_broad_search(user_prompt: str) -> list[str]:
    """Pull 1–2 substantive RQ words into broad queries (not full prompt text)."""

    lower = (user_prompt or "").lower()
    candidates: list[str] = []
    for phrase in (
        "ai techniques",
        "disciplines",
        "adoption",
        "systematic",
        "metaverse",
        "education",
        "learning",
        "generative ai",
    ):
        if phrase in lower and phrase not in {c.lower() for c in candidates}:
            candidates.append(phrase)
    if candidates:
        return candidates[:2]
    return extract_search_keywords(user_prompt, max_terms=2)


def _broad_methodology_terms(index: int, user_prompt: str) -> list[str]:
    """Rotate review/GenAI methodology terms into broad searches."""

    terms = list(_BROAD_METHODOLOGY_TERMS[index % len(_BROAD_METHODOLOGY_TERMS)])
    prompt_lower = (user_prompt or "").lower()
    if any(w in prompt_lower for w in ("ai", "artificial", "generative", "chatgpt", "llm")):
        if "generative AI" not in terms:
            terms.append("generative AI")
    return terms[:2]


def _build_broad_tag_goal(tag_group: list[Tag], user_prompt: str) -> str:
    labels = _tag_labels(tag_group)
    label_phrase = ", ".join(labels) if labels else "core tags"
    prompt_snippet = _truncate_words(user_prompt.strip(), 10)
    topic = f" Topic: {prompt_snippet}." if prompt_snippet else ""
    return (
        f"Broad tag search ({label_phrase}). "
        f"Wider recall using tag search terms only; still on-topic via tags.{topic}"
    )


def plan_broad_tag_search_tasks(
    tags: list[Tag],
    user_prompt: str,
    *,
    num_tasks: int | None = None,
    max_results_per_task: int | None = None,
) -> list[SearchTask]:
    """
    Plan extra Searcher tasks with short, tag-only queries for wider recall.

    These are appended after variant-focused tasks and are not counted against
    ``MAYA_MAX_SEARCH_TASKS``.
    """

    count = num_tasks if num_tasks is not None else get_broad_tag_search_task_count()
    if count < 1 or not tags:
        return []

    limit = (
        max_results_per_task
        if max_results_per_task is not None
        else get_recall_search_results_limit()
    )
    mcp_tool = get_mcp_tool_search()
    term_cap = get_broad_tag_search_max_terms()
    rq_terms = _rq_terms_for_broad_search(user_prompt)
    broad_variant: PromptVariant = {
        "id": "v_broad",
        "label": "Broad tag search",
        "interpretation_text": "Broader literature recall using tag search terms only.",
    }

    tag_groups = _distribute_tags_round_robin(tags, count)
    while len(tag_groups) < count:
        tag_groups.append([tags[len(tag_groups) % len(tags)]])

    tasks: list[SearchTask] = []
    for index, tag_group in enumerate(tag_groups[:count]):
        if not tag_group:
            continue
        explicit_terms = _collect_tag_terms(
            tag_group,
            cap=max(2, term_cap - 2),
            group_index=index,
            variant_index=index,
        )
        explicit_terms.extend(_broad_methodology_terms(index, user_prompt))
        for rq_term in rq_terms:
            if rq_term.lower() not in {t.lower() for t in explicit_terms}:
                explicit_terms.append(rq_term)
        explicit_terms = explicit_terms[:term_cap]
        query = _normalize_query_from_terms(explicit_terms, user_prompt="")
        arxiv_sq = build_arxiv_search_query_for_task(
            anchor_tags=[],
            angle_tags=tag_group,
            variant=broad_variant,
            user_prompt="",
        )
        goal = _build_broad_tag_goal(tag_group, user_prompt)
        tag_ids = [t["id"] for t in tag_group]
        task: SearchTask = {
            "task_id": f"st_broad_{index}",
            "variant_id": broad_variant["id"],
            "variant_label": f"Broad tag search {index + 1}/{count}",
            "tag_ids": tag_ids,
            "anchor_tag_ids": [],
            "angle_tag_ids": tag_ids,
            "tag_labels": _tag_labels(tag_group),
            "anchor_tag_labels": [],
            "angle_tag_labels": _tag_labels(tag_group),
            "search_terms": explicit_terms,
            "search_strategy": "recall",
            "goal": goal,
            "query": query,
            "arxiv_search_query": arxiv_sq,
            "limit": limit,
            "mcp_tool": mcp_tool,
            "mcp_args": build_mcp_args_for_search(
                query, tag_ids, limit, arxiv_search_query=arxiv_sq
            ),
        }
        tasks.append(task)

    return tasks


def extend_with_all_recall_search_tasks(
    tasks: list[SearchTask],
    tags: list[Tag],
    user_prompt: str,
    *,
    rq_type: str = "",
    rq_facets: list | None = None,
    max_results_per_task: int | None = None,
) -> list[SearchTask]:
    """Append broad tag searches and recall archetype tasks."""

    from maya.teams.research.recall_archetypes import extend_with_recall_archetype_tasks

    tasks = extend_with_broad_tag_search_tasks(
        tasks,
        tags,
        user_prompt,
        max_results_per_task=max_results_per_task,
    )
    return extend_with_recall_archetype_tasks(
        tasks,
        tags,
        user_prompt,
        rq_type=rq_type,
        rq_facets=rq_facets,
        max_results_per_task=max_results_per_task,
    )


def extend_with_broad_tag_search_tasks(
    tasks: list[SearchTask],
    tags: list[Tag],
    user_prompt: str,
    *,
    max_results_per_task: int | None = None,
) -> list[SearchTask]:
    """Append broad tag searches after variant-focused tasks."""

    broad = plan_broad_tag_search_tasks(
        tags,
        user_prompt,
        max_results_per_task=max_results_per_task,
    )
    if not broad:
        return tasks
    return [*tasks, *broad]


def plan_search_tasks_with_count(
    selected_variants: list[PromptVariant],
    tags: list[Tag],
    user_prompt: str,
    *,
    max_results_per_task: int | None = None,
    max_search_tasks: int | None = None,
) -> tuple[list[SearchTask], int]:
    tasks = plan_search_tasks(
        selected_variants,
        tags,
        user_prompt,
        max_results_per_task=max_results_per_task,
        max_search_tasks=max_search_tasks,
    )
    return tasks, len(tasks)
