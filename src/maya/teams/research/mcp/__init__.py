"""
MCP integration for Team 1 literature search.
"""

from maya.teams.research.mcp.client import McpNotConfiguredError, call_tool, mcp_session
from maya.teams.research.mcp.mapper import (
    extract_records_from_tool_result,
    make_candidate_id,
    mcp_record_to_candidate,
)
from maya.teams.research.mcp.search import (
    SearchTaskResult,
    build_mcp_args_for_search,
    run_search_task,
    run_search_task_sync,
)

__all__ = [
    "McpNotConfiguredError",
    "SearchTaskResult",
    "build_mcp_args_for_search",
    "call_tool",
    "extract_records_from_tool_result",
    "make_candidate_id",
    "mcp_record_to_candidate",
    "mcp_session",
    "run_search_task",
    "run_search_task_sync",
]
