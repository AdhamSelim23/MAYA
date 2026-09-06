"""
Run one ``SearchTask`` against MCP and return mapped candidates.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Awaitable

from typing_extensions import TypedDict

from maya.teams.research.mcp.client import call_tool, run_on_research_loop
from maya.teams.research.mcp.exceptions import flatten_exception
from maya.teams.research.mcp.diagnostics import (
    McpAttemptDiagnostic,
    McpSearchDiagnostic,
    build_search_diagnostic,
    summarize_mcp_payload,
)
from maya.teams.research.mcp.mapper import (
    extract_records_from_tool_result,
    mcp_record_to_candidate,
)
from maya.teams.research.schemas.types import FailedTask, PaperCandidate, SearchTask
from maya.config import get_arxiv_429_cooldown_sec, get_semantic_scholar_429_cooldown_sec
from maya.teams.research.validation import validate_search_task_limit

# Type for tests: inject a fake MCP caller instead of opening a real session.
ToolCaller = Callable[[str, dict[str, Any]], Awaitable[Any]]



class SearchTaskResult(TypedDict):
    """Outcome of one Searcher task."""

    candidates: list[PaperCandidate]
    failed: FailedTask | None
    diagnostic: McpSearchDiagnostic


def build_mcp_args_for_search(
    query: str,
    tag_ids: list[str],
    limit: int,
    *,
    arxiv_search_query: str | None = None,
) -> dict[str, Any]:
    """
    Standard search arguments documented in ``tools_schema.md``.

    MCP servers may ignore unknown keys; ``tags`` is optional on the server side.
    """

    args: dict[str, Any] = {
        "query": query,
        "limit": limit,
        "tags": tag_ids,
    }
    if arxiv_search_query:
        args["arxiv_search_query"] = arxiv_search_query
    return args


def _is_retryable_error(exc: BaseException) -> bool:
    """Heuristic: connection/timeouts/rate limits are retryable; bad args are not."""

    retryable_types = (TimeoutError, asyncio.TimeoutError, ConnectionError, OSError)
    if isinstance(exc, retryable_types):
        return True
    message = str(exc).lower()
    if "timeout" in message or "connection" in message:
        return True
    if "429" in message or "rate" in message or "too many" in message:
        return True
    if "invalid" in message or "argument" in message:
        return False
    # Default: allow one retry for unknown MCP failures.
    return True


def _retry_backoff_sec(exc: BaseException, attempt: int) -> float:
    """Wait before retrying MCP (longer after client timeout or rate limits)."""

    err_lower = str(exc).lower()
    if "timed out" in err_lower:
        return 25.0 * (attempt + 1)
    if "429" in err_lower or "503" in err_lower:
        if "semantic scholar" in err_lower or "semanticscholar" in err_lower:
            return min(get_semantic_scholar_429_cooldown_sec() * (attempt + 1), 30.0)
        if "arxiv" in err_lower or "export.arxiv" in err_lower:
            return min(get_arxiv_429_cooldown_sec() * (attempt + 1), 45.0)
        return min(get_semantic_scholar_429_cooldown_sec() * (attempt + 1), 25.0)
    return 4.0 * (attempt + 1)


def _max_mcp_attempts(exc: BaseException | None) -> int:
    if exc is not None:
        err_lower = str(exc).lower()
        # maya-papers already retried inside ARXIV_MAX_FETCH_SEC; do not start 5 more full MCP calls.
        if "429" in err_lower and (
            "exceeded" in err_lower or "budget" in err_lower or "time budget" in err_lower
        ):
            return 1
        if "429" in err_lower or "503" in err_lower:
            return 2
        if "timed out" in err_lower:
            return 2
    return 3


async def _call_with_retries(
    caller: ToolCaller,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    max_attempts: int = 3,
) -> tuple[Any, list[McpAttemptDiagnostic]]:
    """Call MCP with backoff on retryable errors."""

    last_exc: BaseException | None = None
    attempts: list[McpAttemptDiagnostic] = []
    attempt = 0
    while attempt < max_attempts:
        try:
            raw = await caller(tool_name, arguments)
            attempts.append(
                {"attempt": attempt + 1, "ok": True},
            )
            return raw, attempts
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "ok": False,
                    "error": flatten_exception(exc),
                },
            )
            max_attempts = min(max_attempts, _max_mcp_attempts(exc))
            if attempt >= max_attempts - 1 or not _is_retryable_error(exc):
                raise
            await asyncio.sleep(_retry_backoff_sec(exc, attempt))
            attempt += 1
    if last_exc:
        raise last_exc
    raise RuntimeError("MCP call failed")


async def run_search_task(
    task: SearchTask,
    *,
    tool_caller: ToolCaller | None = None,
) -> SearchTaskResult:
    """
    Execute ``task`` via MCP and map results to ``PaperCandidate`` list.

    Args:
        task: Planned search task from Research Manager (Phase 4+).
        tool_caller: Optional override for tests (async function).
    """

    try:
        validate_search_task_limit(task["limit"])
    except ValueError as exc:
        diag = build_search_diagnostic(
            task,
            error=str(exc),
            retryable=False,
        )
        return {
            "candidates": [],
            "failed": {
                "task_id": task["task_id"],
                "error": str(exc),
                "retryable": False,
            },
            "diagnostic": diag,
        }

    caller = tool_caller or call_tool
    tool_name = task["mcp_tool"]
    arguments = dict(task["mcp_args"])

    attempts: list[McpAttemptDiagnostic] = []
    try:
        raw, attempts = await _call_with_retries(caller, tool_name, arguments)
    except Exception as exc:  # noqa: BLE001 — convert any MCP failure to FailedTask
        err_text = flatten_exception(exc)
        diag = build_search_diagnostic(
            task,
            error=err_text,
            retryable=_is_retryable_error(exc),
            attempts=attempts,
        )
        return {
            "candidates": [],
            "failed": {
                "task_id": task["task_id"],
                "error": err_text,
                "retryable": _is_retryable_error(exc),
            },
            "diagnostic": diag,
        }

    records = extract_records_from_tool_result(raw)
    _rtype, _preview, record_count = summarize_mcp_payload(raw)
    candidates: list[PaperCandidate] = []
    skipped = 0
    for record in records[: task["limit"]]:
        try:
            candidate = mcp_record_to_candidate(record, task["task_id"])
            source_title = (task.get("deep_search_source_title") or "").strip()
            source_id = (task.get("deep_search_source_candidate_id") or "").strip()
            parent_citations = task.get("deep_search_parent_citation_count")
            parent_influential = task.get("deep_search_parent_influential")
            if source_title or task["task_id"].startswith("ds_"):
                if source_title:
                    candidate["deep_search_source_title"] = source_title
                if source_id:
                    candidate["deep_search_source_candidate_id"] = source_id
                if isinstance(parent_citations, int):
                    candidate["deep_search_parent_citation_count"] = parent_citations
                if parent_influential:
                    candidate["deep_search_parent_influential"] = True
            candidates.append(candidate)
        except ValueError:
            skipped += 1
            continue

    mapping_notes = None
    if record_count > 0 and not candidates:
        mapping_notes = (
            f"MCP returned {record_count} record(s) but none mapped to candidates "
            "(missing title or invalid shape)."
        )
    elif record_count == 0 and raw is not None:
        mapping_notes = (
            "MCP call succeeded but extract_records_from_tool_result found 0 papers. "
            "Check response_preview for unexpected JSON shape."
        )

    diag = build_search_diagnostic(
        task,
        raw_payload=raw,
        records_from_mcp=record_count,
        candidates_mapped=len(candidates),
        records_skipped_mapping=skipped,
        attempts=attempts,
        mapping_notes=mapping_notes,
    )
    return {"candidates": candidates, "failed": None, "diagnostic": diag}


def run_search_task_sync(
    task: SearchTask,
    *,
    tool_caller: ToolCaller | None = None,
) -> SearchTaskResult:
    """Synchronous wrapper around ``run_search_task`` for CLI and tests."""

    return run_on_research_loop(run_search_task(task, tool_caller=tool_caller))
