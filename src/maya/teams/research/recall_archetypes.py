"""
Recall-oriented search archetypes for survey-style research questions.

Adds fixed SearchTask templates (SLR, GenAI, bibliometric, discipline slices)
beyond variant-focused and broad tag planning when the RQ is mapping-shaped and
the user has selected Mapping literature-search mode.
"""

from __future__ import annotations

from maya.config import (
    get_grader_mode,
    get_mcp_tool_search,
    get_recall_search_results_limit,
    get_recall_search_task_count,
)
from maya.teams.research.arxiv_query import build_arxiv_search_query_for_task
from maya.teams.research.mcp.search import build_mcp_args_for_search
from maya.teams.research.planning import (
    _normalize_query_from_terms,
    _tag_labels,
    _truncate_words,
)
from maya.teams.research.schemas.types import PromptVariant, RqFacet, SearchTask, Tag
from maya.teams.research.search_keywords import extract_search_keywords

_COVERAGE_INVENTORY_MARKERS = (
    "discipline",
    "disciplines",
    "technique",
    "techniques",
    "landscape",
    "scope",
    "inventory",
    "coverage",
    "taxonomy",
    "overview",
    "what are the",
    "what disciplines",
)

_REVIEW_INTENT_MARKERS = (
    "systematic",
    "literature review",
    "scoping review",
    "bibliometric",
    "meta-analysis",
    "survey",
    "mapping review",
    "review of",
)

_DISCIPLINE_HINTS = (
    "medical",
    "language",
    "stem",
    "engineering",
    "science",
    "health",
    "nursing",
    "higher education",
    "vocational",
    "k-12",
    "classroom",
)

_RECALL_VARIANT: PromptVariant = {
    "id": "v_recall",
    "label": "Recall archetype",
    "interpretation_text": "Bibliography-shaped recall search for systematic reviews.",
}


def _facet_ids(rq_facets: list[RqFacet] | None) -> set[str]:
    ids: set[str] = set()
    for facet in rq_facets or []:
        fid = str(facet.get("id") or "").strip().lower()
        if fid:
            ids.add(fid)
    return ids


def _asks_coverage_inventory(user_prompt: str) -> bool:
    text = (user_prompt or "").lower()
    return any(marker in text for marker in _COVERAGE_INVENTORY_MARKERS)


def _has_topic_and_method_or_population(rq_facets: list[RqFacet] | None) -> bool:
    ids = _facet_ids(rq_facets)
    if "topic" not in ids:
        return False
    return "method" in ids or "population" in ids


def _mentions_review_intent(user_prompt: str, tags: list[Tag]) -> bool:
    text = (user_prompt or "").lower()
    if any(marker in text for marker in _REVIEW_INTENT_MARKERS):
        return True
    for tag in tags:
        blob = " ".join(
            [
                str(tag.get("label") or ""),
                str(tag.get("description") or ""),
                " ".join(str(t) for t in (tag.get("search_terms") or [])),
            ]
        ).lower()
        if any(marker in blob for marker in _REVIEW_INTENT_MARKERS):
            return True
    return False


def should_enable_recall_archetypes(
    user_prompt: str,
    tags: list[Tag],
    *,
    rq_type: str,
    rq_facets: list[RqFacet] | None = None,
) -> bool:
    """
    Recall archetypes run only for mapping RQs when the user selected Open
    literature-search mode and at least one bibliography-recall signal is present.
    """

    if (rq_type or "").strip().lower() != "mapping":
        return False
    if get_grader_mode() != "open":
        return False
    return (
        _asks_coverage_inventory(user_prompt)
        or _has_topic_and_method_or_population(rq_facets)
        or _mentions_review_intent(user_prompt, tags)
    )


def _topic_terms(user_prompt: str, tags: list[Tag]) -> tuple[str, str]:
    """Pick two short topic phrases from tag search_terms, then labels/prompt."""

    phrases: list[str] = []
    for tag in tags:
        for term in tag.get("search_terms") or []:
            cleaned = str(term).strip()
            if cleaned and cleaned.lower() not in {x.lower() for x in phrases}:
                phrases.append(cleaned)
        label = str(tag.get("label") or "").strip()
        if label and label.lower() not in {x.lower() for x in phrases}:
            phrases.append(label)

    prompt_kws = extract_search_keywords(user_prompt, max_terms=4)
    primary = phrases[0] if phrases else (prompt_kws[0] if prompt_kws else "literature")
    secondary = (
        phrases[1]
        if len(phrases) > 1
        else (prompt_kws[1] if len(prompt_kws) > 1 else "research")
    )
    return primary, secondary


def _mentions_ai(user_prompt: str, tags: list[Tag]) -> bool:
    text = (user_prompt or "").lower()
    if any(
        w in text
        for w in (
            "ai",
            "artificial intelligence",
            "generative",
            "machine learning",
            "technique",
            "chatgpt",
            "llm",
        )
    ):
        return True
    for tag in tags:
        blob = f"{tag.get('label', '')} {tag.get('description', '')}".lower()
        if any(w in blob for w in ("ai", "artificial", "generative", "machine learning")):
            return True
    return False


def _discipline_slices(tags: list[Tag], *, limit: int) -> list[tuple[str, list[str]]]:
    slices: list[tuple[str, list[str]]] = []
    for tag in tags:
        label = str(tag.get("label") or "").strip()
        if not label:
            continue
        lower = label.lower()
        if any(hint in lower for hint in _DISCIPLINE_HINTS):
            terms = list(tag.get("search_terms") or [])[:2]
            if not terms:
                terms = [label]
            slices.append((label, terms))
        if len(slices) >= limit:
            break
    return slices


def infer_recall_archetypes(
    user_prompt: str,
    tags: list[Tag],
    *,
    rq_type: str = "",
    rq_facets: list[RqFacet] | None = None,
    max_archetypes: int | None = None,
) -> list[dict[str, object]]:
    """
    Build recall archetype specs: id, label, goal, search_terms.

    Gated on mapping ``rq_type``, Open grader mode, and bibliography-recall signals.
    """

    cap = max_archetypes if max_archetypes is not None else get_recall_search_task_count()
    if cap < 1:
        return []
    if not should_enable_recall_archetypes(
        user_prompt, tags, rq_type=rq_type, rq_facets=rq_facets
    ):
        return []

    primary, secondary = _topic_terms(user_prompt, tags)
    survey_like = _asks_coverage_inventory(user_prompt) or _mentions_review_intent(
        user_prompt, tags
    )

    archetypes: list[dict[str, object]] = []

    archetypes.append(
        {
            "id": "slr",
            "label": "SLR recall",
            "goal": (
                f"Recall systematic literature reviews on {primary} and {secondary}. "
                f"Find bibliography-shaped review papers."
            ),
            "search_terms": ["systematic literature review", primary, secondary],
        }
    )
    archetypes.append(
        {
            "id": "bibliometric",
            "label": "Bibliometric recall",
            "goal": (
                f"Recall bibliometric and mapping studies for {primary} / {secondary}."
            ),
            "search_terms": ["bibliometric", primary, secondary],
        }
    )

    if _mentions_ai(user_prompt, tags):
        archetypes.append(
            {
                "id": "genai",
                "label": "GenAI recall",
                "goal": (
                    f"Recall generative-AI papers in {primary} and {secondary} "
                    "(ChatGPT, LLM, generative AI)."
                ),
                "search_terms": ["generative AI", "ChatGPT", primary, secondary],
            }
        )
        archetypes.append(
            {
                "id": "ai_techniques",
                "label": "AI techniques recall",
                "goal": (
                    f"Recall AI technique papers (NLP, computer vision, intelligent tutoring) "
                    f"for {primary} / {secondary}."
                ),
                "search_terms": [
                    "machine learning",
                    "NLP",
                    "intelligent tutoring",
                    primary,
                ],
            }
        )

    for index, (disc_label, disc_terms) in enumerate(_discipline_slices(tags, limit=2)):
        archetypes.append(
            {
                "id": f"discipline_{index}",
                "label": f"Discipline recall ({disc_label})",
                "goal": (
                    f"Recall discipline-specific papers for {disc_label} "
                    f"within {primary} / {secondary}."
                ),
                "search_terms": [*disc_terms[:2], secondary],
            }
        )

    if survey_like:
        rq_snippet = _truncate_words(user_prompt.strip(), 6)
        archetypes.append(
            {
                "id": "rq_scope",
                "label": "RQ scope recall",
                "goal": (
                    f"Broad recall aligned to the research question: {rq_snippet}."
                ),
                "search_terms": extract_search_keywords(user_prompt, max_terms=4),
            }
        )

    seen_ids: set[str] = set()
    unique: list[dict[str, object]] = []
    for row in archetypes:
        aid = str(row["id"])
        if aid in seen_ids:
            continue
        seen_ids.add(aid)
        unique.append(row)

    return unique[:cap]


def plan_recall_archetype_tasks(
    tags: list[Tag],
    user_prompt: str,
    *,
    rq_type: str = "",
    rq_facets: list[RqFacet] | None = None,
    num_tasks: int | None = None,
    max_results_per_task: int | None = None,
) -> list[SearchTask]:
    """Plan recall archetype SearchTasks with short, distinct queries."""

    specs = infer_recall_archetypes(
        user_prompt,
        tags,
        rq_type=rq_type,
        rq_facets=rq_facets,
        max_archetypes=num_tasks,
    )
    if not specs:
        return []

    limit = (
        max_results_per_task
        if max_results_per_task is not None
        else get_recall_search_results_limit()
    )
    mcp_tool = get_mcp_tool_search()
    tag_ids = [t["id"] for t in tags[:4]]
    tasks: list[SearchTask] = []

    for index, spec in enumerate(specs):
        terms = [str(t).strip() for t in (spec.get("search_terms") or []) if str(t).strip()]
        query = _normalize_query_from_terms(terms, user_prompt="")
        arxiv_sq = build_arxiv_search_query_for_task(
            anchor_tags=tags[:2],
            angle_tags=tags[2:4],
            variant=_RECALL_VARIANT,
            user_prompt=user_prompt,
        )
        archetype_id = str(spec["id"]).replace("-", "_")
        label = str(spec.get("label") or archetype_id)
        goal = str(spec.get("goal") or f"Recall archetype: {label}.")
        task: SearchTask = {
            "task_id": f"st_recall_{archetype_id}",
            "variant_id": _RECALL_VARIANT["id"],
            "variant_label": label,
            "tag_ids": tag_ids,
            "anchor_tag_ids": tag_ids[:2],
            "angle_tag_ids": tag_ids[2:],
            "tag_labels": _tag_labels(tags[:4]),
            "anchor_tag_labels": _tag_labels(tags[:2]),
            "angle_tag_labels": _tag_labels(tags[2:4]),
            "search_terms": terms,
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


def extend_with_recall_archetype_tasks(
    tasks: list[SearchTask],
    tags: list[Tag],
    user_prompt: str,
    *,
    rq_type: str = "",
    rq_facets: list[RqFacet] | None = None,
    max_results_per_task: int | None = None,
) -> list[SearchTask]:
    """Append recall archetype searches after variant and broad tasks."""

    recall = plan_recall_archetype_tasks(
        tags,
        user_prompt,
        rq_type=rq_type,
        rq_facets=rq_facets,
        max_results_per_task=max_results_per_task,
    )
    if not recall:
        return tasks
    return [*tasks, *recall]
