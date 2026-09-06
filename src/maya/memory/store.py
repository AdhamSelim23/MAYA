"""
Store a ``MemoryRecord`` in SQLite (Conductor-only caller).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from maya.memory.compact import (
    build_snippet_summary,
    compact_research_report,
    compact_results_report,
)
from maya.memory.db import memory_connection
from maya.memory.schemas.types import MemoryRecord, StorageMode, StoreMemoryResult


def _validate_record(record: MemoryRecord) -> None:
    if not (record.get("thread_id") or "").strip():
        raise ValueError("MemoryRecord.thread_id is required")
    if not (record.get("run_id") or "").strip():
        raise ValueError("MemoryRecord.run_id is required")
    if not (record.get("user_prompt") or "").strip():
        raise ValueError("MemoryRecord.user_prompt is required")

    mode = record.get("storage_mode")
    if mode not in ("full", "compact"):
        raise ValueError("MemoryRecord.storage_mode must be 'full' or 'compact'")


def _prepare_payloads(
    record: MemoryRecord,
    storage_mode: StorageMode,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    research = record.get("research_report")
    results = record.get("results_report")

    if storage_mode == "compact":
        research_out = compact_research_report(research) if research else None
        results_out = compact_results_report(results) if results else None
    else:
        research_out = dict(research) if research else None
        results_out = dict(results) if results else None

    return research_out, results_out


def store_memory(record: MemoryRecord) -> StoreMemoryResult:
    """
    Persist one memory record.

    Generates ``record_id`` and ``stored_at`` when omitted.

    Args:
        record: Full or partial record from Conductor after G_confirm.

    Returns:
        ``StoreMemoryResult`` with assigned ``record_id``.
    """

    _validate_record(record)

    record_id = (record.get("record_id") or "").strip() or uuid.uuid4().hex
    stored_at = (record.get("stored_at") or "").strip() or datetime.now(
        timezone.utc
    ).isoformat()
    storage_mode: StorageMode = record.get("storage_mode") or "compact"

    research_json, results_json = _prepare_payloads(record, storage_mode)
    summary = build_snippet_summary(
        user_prompt=record["user_prompt"],
        research_report=research_json,
        results_report=results_json,
    )

    research_text = (
        json.dumps(research_json, ensure_ascii=False) if research_json else None
    )
    results_text = json.dumps(results_json, ensure_ascii=False) if results_json else None

    with memory_connection() as conn:
        conn.execute(
            """
            INSERT INTO memory_records (
                record_id, thread_id, run_id, stored_at, user_prompt,
                storage_mode, summary, research_report_json, results_report_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                record["thread_id"],
                record["run_id"],
                stored_at,
                record["user_prompt"],
                storage_mode,
                summary,
                research_text,
                results_text,
            ),
        )
        conn.commit()

    return {
        "record_id": record_id,
        "thread_id": record["thread_id"],
        "storage_mode": storage_mode,
    }
