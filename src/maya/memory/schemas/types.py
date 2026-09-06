"""
Typed data contracts for Memory.

See ``docs/conductor-memory-phase1-architecture.md`` section C.
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from typing_extensions import TypedDict

StorageMode = Literal["full", "compact"]


class MemorySnippet(TypedDict):
    """One prior run summary returned by retrieve."""

    run_id: str
    stored_at: str
    user_prompt: str
    research_status: NotRequired[str | None]
    results_status: NotRequired[str | None]
    summary: str


class MemoryContext(TypedDict):
    """Output of ``retrieve_memory`` for Conductor / Team 1 context."""

    thread_id: str
    record_count: int
    snippets: list[MemorySnippet]
    briefing_text: NotRequired[str]


class MemoryRecord(TypedDict, total=False):
    """
    One stored run (written after G_confirm).

    ``research_report`` / ``results_report`` are JSON-friendly dicts
    (``ResearchReport`` / ``ResultsReport`` shapes).
    """

    record_id: str
    thread_id: str
    run_id: str
    stored_at: str
    user_prompt: str
    storage_mode: StorageMode
    research_report: dict[str, Any] | None
    results_report: dict[str, Any] | None


class StoreMemoryResult(TypedDict):
    """Outcome of ``store_memory``."""

    record_id: str
    thread_id: str
    storage_mode: StorageMode
