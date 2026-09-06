"""
Structured diagnostics for MCP search calls (GUI and API debugging).
"""

from __future__ import annotations

import json
from typing import Any

from typing_extensions import TypedDict

from maya.teams.research.schemas.types import SearchTask


class McpAttemptDiagnostic(TypedDict, total=False):
    """One MCP invoke attempt (including retries)."""

    attempt: int
    ok: bool
    error: str


class McpSearchDiagnostic(TypedDict, total=False):
    """Per SearchTask outcome for Conductor / GUI."""

    task_id: str
    goal: str
    variant_label: str
    tag_labels: list[str]
    mcp_tool: str
    query: str
    mcp_args: dict[str, Any]
    status: str  # ok | error | empty
    attempts: list[McpAttemptDiagnostic]
    records_from_mcp: int
    candidates_mapped: int
    records_skipped_mapping: int
    error: str
    retryable: bool
    response_preview: str
    response_type: str
    mapping_notes: str
    query_char_count: int
    arxiv_query_hint: str


_MAX_PREVIEW_CHARS = 4000


def _truncate(text: str, limit: int = _MAX_PREVIEW_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… ({len(text) - limit} more chars)"


def summarize_mcp_payload(payload: Any) -> tuple[str, str, int]:
    """
    Build a JSON preview, type label, and record count from raw MCP output.

    Returns:
        ``(response_type, response_preview, records_count)``
    """

    if payload is None:
        return "null", "null", 0

    if isinstance(payload, str):
        preview = _truncate(payload)
        try:
            parsed = json.loads(payload)
            return summarize_mcp_payload(parsed)
        except json.JSONDecodeError:
            return "string", preview, 0

    if isinstance(payload, list):
        records = [x for x in payload if isinstance(x, dict)]
        preview = _truncate(json.dumps(payload, indent=2, ensure_ascii=False))
        return "list", preview, len(records)

    if isinstance(payload, dict):
        for key in ("results", "papers", "items", "works"):
            nested = payload.get(key)
            if isinstance(nested, list):
                records = [x for x in nested if isinstance(x, dict)]
                preview = _truncate(json.dumps(payload, indent=2, ensure_ascii=False))
                return f"dict[{key}]", preview, len(records)
        if any(k in payload for k in ("title", "paper_title", "name")):
            preview = _truncate(json.dumps(payload, indent=2, ensure_ascii=False))
            return "dict[single_paper]", preview, 1
        preview = _truncate(json.dumps(payload, indent=2, ensure_ascii=False))
        return "dict", preview, 0

    preview = _truncate(repr(payload))
    return type(payload).__name__, preview, 0


def build_search_diagnostic(
    task: SearchTask,
    *,
    raw_payload: Any | None = None,
    records_from_mcp: int = 0,
    candidates_mapped: int = 0,
    records_skipped_mapping: int = 0,
    error: str | None = None,
    retryable: bool = False,
    attempts: list[McpAttemptDiagnostic] | None = None,
    mapping_notes: str | None = None,
) -> McpSearchDiagnostic:
    """Assemble one diagnostic row for a search task."""

    response_type = "none"
    response_preview = ""
    if raw_payload is not None:
        response_type, response_preview, inferred = summarize_mcp_payload(raw_payload)
        if records_from_mcp == 0:
            records_from_mcp = inferred

    if error:
        status = "error"
    elif candidates_mapped > 0:
        status = "ok"
    elif records_from_mcp > 0:
        status = "empty"
    else:
        status = "empty"

    query_text = task.get("query") or str((task.get("mcp_args") or {}).get("query", ""))
    arxiv_hint = (
        str(task.get("arxiv_search_query") or "").strip()
        or str((task.get("mcp_args") or {}).get("arxiv_search_query") or "").strip()
    )
    if not arxiv_hint:
        try:
            from maya_papers_mcp.arxiv_client import build_arxiv_search_query

            arxiv_hint = build_arxiv_search_query(query_text)
        except Exception:  # noqa: BLE001
            arxiv_hint = "(could not build arXiv query preview)"

    diag: McpSearchDiagnostic = {
        "task_id": task["task_id"],
        "mcp_tool": task.get("mcp_tool") or "search_papers",
        "query": query_text,
        "goal": str(task.get("goal") or ""),
        "variant_label": str(task.get("variant_label") or ""),
        "tag_labels": list(task.get("tag_labels") or []),
        "query_char_count": len(query_text),
        "arxiv_query_hint": arxiv_hint,
        "mcp_args": dict(task.get("mcp_args") or {}),
        "status": status,
        "attempts": attempts or [],
        "records_from_mcp": records_from_mcp,
        "candidates_mapped": candidates_mapped,
        "records_skipped_mapping": records_skipped_mapping,
        "response_type": response_type,
        "response_preview": response_preview,
    }
    if error:
        diag["error"] = error
        diag["retryable"] = retryable
    if mapping_notes:
        diag["mapping_notes"] = mapping_notes
    return diag
