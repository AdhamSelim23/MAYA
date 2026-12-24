"""
Fetch full paper text via MCP ``get_paper_fulltext``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from maya_papers_mcp.safe_http import redact_text
from typing_extensions import TypedDict

from maya.config import get_mcp_tool_fulltext
from maya.teams.research.mcp.client import run_on_research_loop
from maya.teams.research.schemas.types import PaperCandidate, ScoredPaper
from maya.teams.results.mcp.client import call_results_tool
from maya.teams.results.mcp.mapper import (
    mcp_payload_to_fullpaper,
    truncate_fullpaper_sections,
)
from maya.teams.results.schemas.types import FullPaperDocument

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[Any]]


class FetchFulltextResult(TypedDict):
    """Outcome of one full-text fetch."""

    document: FullPaperDocument | None
    error: str | None
    retryable: bool


def build_mcp_args_for_fulltext(
    candidate: PaperCandidate,
) -> dict[str, Any]:
    """
    Standard fulltext arguments documented in ``tools_schema.md``.
    """

    args: dict[str, Any] = {"candidate_id": candidate["candidate_id"]}
    doi = candidate.get("doi")
    if doi:
        args["doi"] = doi
    url = candidate.get("url")
    if url:
        args["url"] = url
    title = candidate.get("title")
    if title:
        args["title"] = title
    return args


def _is_retryable_error(exc: BaseException) -> bool:
    retryable_types = (TimeoutError, asyncio.TimeoutError, ConnectionError, OSError)
    if isinstance(exc, retryable_types):
        return True
    message = str(exc).lower()
    if "timeout" in message or "connection" in message:
        return True
    if "invalid" in message or "argument" in message:
        return False
    return True


async def fetch_paper_fulltext(
    scored_paper: ScoredPaper,
    *,
    tool_caller: ToolCaller | None = None,
    tool_name: str | None = None,
    truncate: bool = True,
) -> FetchFulltextResult:
    """
    Load full text for one ``ScoredPaper`` via MCP.

    Args:
        scored_paper: Paper from Team 1 (uses nested ``candidate``).
        tool_caller: Optional override for tests.
        tool_name: Override MCP tool name.
        truncate: Apply per-section char budget when True.
    """

    candidate = scored_paper["candidate"]
    caller = tool_caller or call_results_tool
    name = tool_name or get_mcp_tool_fulltext()
    arguments = build_mcp_args_for_fulltext(candidate)

    try:
        raw = await caller(name, arguments)
    except Exception as exc:
        return {
            "document": None,
            "error": redact_text(exc),
            "retryable": _is_retryable_error(exc),
        }

    try:
        document = mcp_payload_to_fullpaper(
            raw,
            candidate_id=candidate["candidate_id"],
            title=candidate["title"],
        )
    except ValueError as exc:
        return {
            "document": None,
            "error": redact_text(exc),
            "retryable": False,
        }

    if truncate:
        document = truncate_fullpaper_sections(document)

    return {"document": document, "error": None, "retryable": False}


def fetch_paper_fulltext_sync(
    scored_paper: ScoredPaper,
    *,
    tool_caller: ToolCaller | None = None,
    tool_name: str | None = None,
    truncate: bool = True,
) -> FetchFulltextResult:
    """Synchronous wrapper for CLI and tests."""

    return run_on_research_loop(
        fetch_paper_fulltext(
            scored_paper,
            tool_caller=tool_caller,
            tool_name=tool_name,
            truncate=truncate,
        )
    )
