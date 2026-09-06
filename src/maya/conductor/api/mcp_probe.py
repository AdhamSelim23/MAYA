"""
One-shot MCP search probe for debugging (no full Conductor run).
"""

from __future__ import annotations

from typing import Any

from maya.conductor.mcp_settings import apply_mcp_settings_to_env, load_mcp_settings
from maya.config import get_max_results_per_task, get_mcp_tool_search
from maya.teams.research.mcp.search import (
    build_mcp_args_for_search,
    run_search_task_sync,
)
from maya.teams.research.schemas.types import SearchTask


def probe_mcp_search(
    query: str,
    *,
    limit: int | None = None,
) -> dict[str, Any]:
    """
    Run a single ``search_papers`` MCP call and return full diagnostics.

    Useful when the GUI shows ``papers_retrieved: 0``.
    """

    lim = limit if limit is not None else min(5, get_max_results_per_task())
    apply_mcp_settings_to_env(load_mcp_settings())
    task: SearchTask = {
        "task_id": "probe_0",
        "variant_id": "probe",
        "tag_ids": [],
        "query": query.strip(),
        "limit": lim,
        "mcp_tool": get_mcp_tool_search(),
        "mcp_args": build_mcp_args_for_search(query.strip(), [], lim),
    }
    result = run_search_task_sync(task)
    diag = result.get("diagnostic") or {}
    return {
        "ok": result.get("failed") is None and len(result.get("candidates") or []) > 0,
        "candidates_count": len(result.get("candidates") or []),
        "failed": result.get("failed"),
        "diagnostic": diag,
        "planned_tasks_hint": (
            "This probe runs one search. A full run uses MAYA_MAX_SEARCH_TASKS "
            "parallel tasks with longer combined queries."
        ),
    }
