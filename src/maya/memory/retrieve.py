"""
Retrieve prior memory for a ``thread_id`` (Conductor-only caller).
"""

from __future__ import annotations

import json
from typing import Any

from maya.config import get_memory_retrieve_limit
from maya.memory.compact import build_briefing_text
from maya.memory.db import memory_connection
from maya.memory.schemas.types import MemoryContext, MemorySnippet


def _status_from_report_json(text: str | None) -> str | None:
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        return str(data.get("status")) if data.get("status") is not None else None
    return None


def count_thread_memory_records(thread_id: str) -> int:
    """Return how many memory records exist for ``thread_id`` (all time)."""

    tid = (thread_id or "").strip()
    if not tid:
        return 0

    with memory_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM memory_records WHERE thread_id = ?",
            (tid,),
        ).fetchone()
    return int(row["n"]) if row else 0


def retrieve_memory(
    thread_id: str,
    *,
    limit: int | None = None,
) -> MemoryContext:
    """
    Load the most recent memory records for a thread.

    Args:
        thread_id: User/project conversation id.
        limit: Max records (default from ``MAYA_MEMORY_RETRIEVE_LIMIT``).

    Returns:
        ``MemoryContext`` with snippets newest-first.
    """

    tid = (thread_id or "").strip()
    if not tid:
        raise ValueError("thread_id is required for retrieve_memory")

    cap = limit if limit is not None else get_memory_retrieve_limit()

    snippets: list[MemorySnippet] = []

    with memory_connection() as conn:
        rows = conn.execute(
            """
            SELECT record_id, thread_id, run_id, stored_at, user_prompt,
                   summary, research_report_json, results_report_json
            FROM memory_records
            WHERE thread_id = ?
            ORDER BY stored_at DESC
            LIMIT ?
            """,
            (tid, cap),
        ).fetchall()

    for row in rows:
        research_status = _status_from_report_json(row["research_report_json"])
        results_status = _status_from_report_json(row["results_report_json"])
        snippet: MemorySnippet = {
            "run_id": row["run_id"],
            "stored_at": row["stored_at"],
            "user_prompt": row["user_prompt"],
            "summary": row["summary"],
        }
        if research_status is not None:
            snippet["research_status"] = research_status
        if results_status is not None:
            snippet["results_status"] = results_status
        snippets.append(snippet)

    context: MemoryContext = {
        "thread_id": tid,
        "record_count": len(snippets),
        "snippets": snippets,
    }

    briefing = build_briefing_text(snippets)
    if briefing:
        context["briefing_text"] = briefing

    return context


def load_record_reports(record_id: str) -> dict[str, Any]:
    """
    Load full stored JSON blobs for one record (Conductor/debug).

    Returns:
        Dict with ``research_report`` and ``results_report`` keys (may be null).
    """

    rid = (record_id or "").strip()
    if not rid:
        raise ValueError("record_id is required")

    with memory_connection() as conn:
        row = conn.execute(
            """
            SELECT research_report_json, results_report_json
            FROM memory_records WHERE record_id = ?
            """,
            (rid,),
        ).fetchone()

    if row is None:
        raise ValueError(f"unknown record_id: {rid}")

    def _parse(text: str | None) -> dict[str, Any] | None:
        if not text:
            return None
        data = json.loads(text)
        return data if isinstance(data, dict) else None

    return {
        "research_report": _parse(row["research_report_json"]),
        "results_report": _parse(row["results_report_json"]),
    }
