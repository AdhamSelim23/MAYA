"""
LLM-assisted search task planning for the Research Manager.

Chooses anchor tags (shared by every Searcher), per-task angle tags, queries, and goals.
Falls back to deterministic ``plan_search_tasks`` on failure.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from maya.config import get_max_results_per_task, get_max_search_tasks
from maya.llm_budget import json_dumps_compact
from maya.llm_usage import TokenUsageEvent
from maya.teams.research.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
)
from maya.teams.research.arxiv_query import build_arxiv_search_query_for_task
from maya.teams.research.mcp.search import build_mcp_args_for_search
from maya.config import get_mcp_tool_search
from maya.teams.research.planning import (
    _build_search_goal,
    _merge_tag_lists,
    _normalize_query_from_terms,
    _pick_anchor_tags,
    _tag_by_id,
    _tag_labels,
    extend_with_all_recall_search_tasks,
    plan_search_tasks,
)
from maya.teams.research.schemas.types import PromptVariant, SearchTask, Tag

RM_PLAN_SYSTEM = SystemMessage(
    content=(
        "You are the Research Manager planning parallel literature searches (arXiv/MCP).\n"
        "Respond with JSON only.\n\n"
        "Schema:\n"
        "{\n"
        '  "anchor_tag_ids": ["tag_id", ...],\n'
        '  "tasks": [\n'
        "    {\n"
        '      "variant_id": "...",\n'
        '      "angle_tag_ids": ["tag_id", ...],\n'
        '      "search_terms": ["keyword1", "keyword2", ...],\n'
        '      "goal": "one sentence mission for this Searcher"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Rules:\n"
        "- anchor_tag_ids: 2–4 tags that NARROW scope for ALL searches (core topic, "
        "methods, or population). Every task must stay relevant to these.\n"
        "- angle_tag_ids: 1–3 EXTRA tags per task (different per variant) to diversify.\n"
        "- search_terms: 4–6 short keywords/phrases for OpenAlex (no full sentences). "
        "One primary phrase per task; do not stack every anchor and angle term into one query. "
        "Prefer terms from provided tag search_terms when useful.\n"
        "- One task per selected variant (same variant_id values as input).\n"
        "- Queries must be distinct across tasks (diversity via different primary phrases, "
        "not longer keyword lists).\n"
        "- Do not invent tag or variant ids."
    )
)


def _slim_tags(tags: list[Tag]) -> list[dict[str, Any]]:
    return [
        {
            "id": t["id"],
            "label": t.get("label", ""),
            "description": (t.get("description") or "")[:300],
            "search_terms": (t.get("search_terms") or [])[:12],
        }
        for t in tags
    ]


def _slim_variants(variants: list[PromptVariant]) -> list[dict[str, str]]:
    return [
        {
            "id": v["id"],
            "label": v.get("label", v["id"]),
            "interpretation_text": (v.get("interpretation_text") or "")[:500],
        }
        for v in variants
    ]


def _validate_llm_plan(
    data: dict[str, Any],
    variants: list[PromptVariant],
    tags: list[Tag],
) -> tuple[list[Tag], list[dict[str, Any]]]:
    tag_map = _tag_by_id(tags)
    variant_ids = {v["id"] for v in variants}

    anchor_ids = [str(x) for x in (data.get("anchor_tag_ids") or [])]
    if not anchor_ids:
        anchor_ids = [t["id"] for t in _pick_anchor_tags(tags)]
    anchor_tags = [tag_map[i] for i in anchor_ids if i in tag_map]
    if len(anchor_tags) < 1:
        anchor_tags = _pick_anchor_tags(tags)

    raw_tasks = data.get("tasks") or []
    if not isinstance(raw_tasks, list):
        raise ValueError("tasks must be a list")

    normalized: list[dict[str, Any]] = []
    seen_variants: set[str] = set()
    for row in raw_tasks:
        if not isinstance(row, dict):
            continue
        vid = str(row.get("variant_id") or "")
        if vid not in variant_ids or vid in seen_variants:
            continue
        seen_variants.add(vid)
        angle_ids = [str(x) for x in (row.get("angle_tag_ids") or []) if str(x) in tag_map]
        terms = [str(x).strip() for x in (row.get("search_terms") or []) if str(x).strip()]
        goal = str(row.get("goal") or "").strip()
        normalized.append(
            {
                "variant_id": vid,
                "angle_tag_ids": angle_ids,
                "search_terms": terms,
                "goal": goal,
            }
        )

    if len(normalized) < len(variants):
        missing = [v for v in variants if v["id"] not in seen_variants]
        raise ValueError(f"LLM plan missing tasks for variants: {[v['id'] for v in missing]}")

    return anchor_tags, normalized


def _tasks_from_llm_rows(
    *,
    variants: list[PromptVariant],
    tags: list[Tag],
    anchor_tags: list[Tag],
    rows: list[dict[str, Any]],
    user_prompt: str,
    limit: int,
    mcp_tool: str,
) -> list[SearchTask]:
    tag_map = _tag_by_id(tags)
    variant_map = {v["id"]: v for v in variants}
    tool = mcp_tool or get_mcp_tool_search()
    tasks: list[SearchTask] = []

    for group_index, row in enumerate(rows):
        vid = row["variant_id"]
        variant = variant_map[vid]
        angle_tags = [tag_map[i] for i in row["angle_tag_ids"] if i in tag_map]
        task_tags = _merge_tag_lists(anchor_tags, angle_tags)
        terms = row.get("search_terms") or []
        query = _normalize_query_from_terms(terms, user_prompt=user_prompt)
        arxiv_sq = build_arxiv_search_query_for_task(
            anchor_tags=anchor_tags,
            angle_tags=angle_tags,
            variant=variant,
            user_prompt=user_prompt,
        )
        goal = row.get("goal") or _build_search_goal(
            variant,
            task_tags,
            user_prompt,
            anchor_tags=anchor_tags,
            angle_tags=angle_tags,
            group_index=group_index,
            num_groups=len(rows),
        )
        task_id = f"st_{vid}_{group_index}".replace("-", "_")
        tag_ids = [t["id"] for t in task_tags]
        task: SearchTask = {
            "task_id": task_id,
            "variant_id": vid,
            "variant_label": (variant.get("label") or vid).strip(),
            "tag_ids": tag_ids,
            "anchor_tag_ids": [t["id"] for t in anchor_tags],
            "angle_tag_ids": [t["id"] for t in angle_tags],
            "tag_labels": _tag_labels(task_tags),
            "anchor_tag_labels": _tag_labels(anchor_tags),
            "angle_tag_labels": _tag_labels(angle_tags),
            "search_terms": list(terms),
            "goal": goal,
            "query": query,
            "arxiv_search_query": arxiv_sq,
            "limit": limit,
            "mcp_tool": tool,
            "search_strategy": "focused",
            "mcp_args": build_mcp_args_for_search(
                query, tag_ids, limit, arxiv_search_query=arxiv_sq
            ),
        }
        tasks.append(task)
    return tasks


def plan_search_tasks_llm(
    selected_variants: list[PromptVariant],
    tags: list[Tag],
    user_prompt: str,
    *,
    max_results_per_task: int | None = None,
    max_search_tasks: int | None = None,
) -> tuple[list[SearchTask], int, list[TokenUsageEvent]]:
    """
    Plan searches via Research Manager LLM.

    Returns tasks, count, and token usage events.
    """

    if not selected_variants:
        raise ValueError("plan_search_tasks_llm requires variants")
    if not tags:
        raise ValueError("plan_search_tasks_llm requires tags")

    limit = max_results_per_task if max_results_per_task is not None else get_max_results_per_task()
    cap = max_search_tasks if max_search_tasks is not None else get_max_search_tasks()

    payload = {
        "user_prompt": user_prompt,
        "max_tasks": cap,
        "tags": _slim_tags(tags),
        "selected_variants": _slim_variants(selected_variants),
    }
    human = HumanMessage(
        content=(
            "Plan one SearchTask per selected variant. "
            f"Cap total tasks at {cap}.\n\n"
            f"{json_dumps_compact(payload)}"
        )
    )

    llm = make_chat_model()
    data, events = invoke_json_with_retry(
        llm,
        [RM_PLAN_SYSTEM, human],
        agent_id="research_manager_plan",
    )

    anchor_tags, rows = _validate_llm_plan(data, selected_variants, tags)
    rows = rows[:cap]

    tasks = _tasks_from_llm_rows(
        variants=selected_variants,
        tags=tags,
        anchor_tags=anchor_tags,
        rows=rows,
        user_prompt=user_prompt,
        limit=limit,
        mcp_tool=get_mcp_tool_search(),
    )
    return tasks, len(tasks), events


def plan_search_tasks_auto(
    selected_variants: list[PromptVariant],
    tags: list[Tag],
    user_prompt: str,
    *,
    rq_type: str = "",
    rq_facets: list | None = None,
    max_results_per_task: int | None = None,
    max_search_tasks: int | None = None,
    use_llm: bool = True,
) -> tuple[list[SearchTask], int, list[TokenUsageEvent]]:
    """Try LLM planning when enabled; otherwise deterministic planning."""

    from maya.config import get_rm_llm_search_plan_enabled

    if use_llm and get_rm_llm_search_plan_enabled():
        try:
            tasks, count, events = plan_search_tasks_llm(
                selected_variants,
                tags,
                user_prompt,
                max_results_per_task=max_results_per_task,
                max_search_tasks=max_search_tasks,
            )
            tasks = extend_with_all_recall_search_tasks(
                tasks,
                tags,
                user_prompt,
                rq_type=rq_type,
                rq_facets=rq_facets,
                max_results_per_task=max_results_per_task,
            )
            return tasks, len(tasks), events
        except Exception:
            pass
    tasks = plan_search_tasks(
        selected_variants,
        tags,
        user_prompt,
        max_results_per_task=max_results_per_task,
        max_search_tasks=max_search_tasks,
    )
    tasks = extend_with_all_recall_search_tasks(
        tasks,
        tags,
        user_prompt,
        rq_type=rq_type,
        rq_facets=rq_facets,
        max_results_per_task=max_results_per_task,
    )
    return tasks, len(tasks), []
