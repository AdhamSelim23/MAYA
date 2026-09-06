"""
MCP and in-process tools for Team 2 full-text analysis.
"""

from maya.teams.results.mcp.client import (
    McpNotConfiguredError,
    call_results_tool,
    results_mcp_session,
)
from maya.teams.results.mcp.fetch import (
    FetchFulltextResult,
    build_mcp_args_for_fulltext,
    fetch_paper_fulltext,
    fetch_paper_fulltext_sync,
)
from maya.teams.results.mcp.highlight_tool import (
    HighlightToolResult,
    highlight_sections,
    make_highlight_id,
)
from maya.teams.results.mcp.mapper import (
    extract_fulltext_record_from_tool_result,
    mcp_payload_to_fullpaper,
    truncate_fullpaper_sections,
)

__all__ = [
    "FetchFulltextResult",
    "HighlightToolResult",
    "McpNotConfiguredError",
    "build_mcp_args_for_fulltext",
    "call_results_tool",
    "extract_fulltext_record_from_tool_result",
    "fetch_paper_fulltext",
    "fetch_paper_fulltext_sync",
    "highlight_sections",
    "make_highlight_id",
    "mcp_payload_to_fullpaper",
    "results_mcp_session",
    "truncate_fullpaper_sections",
]
