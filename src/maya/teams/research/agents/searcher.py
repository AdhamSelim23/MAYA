"""
Searcher agent — run one ``SearchTask`` via MCP (deterministic, no LLM).
"""

from __future__ import annotations

from typing import Any

from maya.teams.research.mcp.search import ToolCaller, run_search_task_sync
from maya.teams.research.schemas.types import SearchTask, Team1State


def run_searcher(
    state: Team1State,
    *,
    tool_caller: ToolCaller | None = None,
) -> dict[str, object]:
    """
    Run a single planned search task.

    Expects ``search_task`` on state (set by LangGraph ``Send`` in Phase 5).
    Appends candidates and optional ``failed_tasks`` entry.
    """

    task: SearchTask | None = state.get("search_task")  # type: ignore[typeddict-item]
    if not task:
        raise ValueError("search_task is required on state for searcher node")

    result = run_search_task_sync(task, tool_caller=tool_caller)
    # ``raw_candidates`` is merged by LangGraph (operator.add) before dedupe.
    update: dict[str, Any] = {
        "raw_candidates": result["candidates"],
        "search_diagnostics": [result["diagnostic"]],
    }
    if result["failed"]:
        update["failed_tasks"] = [result["failed"]]
    return update
