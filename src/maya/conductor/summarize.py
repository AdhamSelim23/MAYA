"""
Deterministic run summary and G_confirm preview (no LLM).
"""

from __future__ import annotations

from typing import Any

from maya.conductor.schemas.types import (
    ConductorState,
    MemoryRecordPreview,
    RunSummary,
)
from maya.memory.schemas.types import MemoryContext
from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.schemas.types import ResultsReport


def _research_summary_line(report: ResearchReport | None) -> str:
    if not report:
        return "none"
    status = report.get("status", "?")
    count = len(report.get("papers") or [])
    scored = (report.get("stats") or {}).get("scored_count", count)
    return f"{scored} papers scored; status {status}"


def _results_summary_line(report: ResultsReport | None) -> str:
    if not report:
        return "none"
    status = report.get("status", "?")
    analyzed = report.get("papers_analyzed_count", 0)
    draft_len = len(str(report.get("draft_markdown") or ""))
    return f"{analyzed} analyzed; draft {draft_len} chars; status {status}"


def build_memory_preview(state: ConductorState) -> MemoryRecordPreview:
    """Build ``MemoryRecordPreview`` for G_confirm UI."""

    ctx: MemoryContext = state.get("memory_context") or {
        "thread_id": state["thread_id"],
        "record_count": 0,
        "snippets": [],
    }
    prior = int(ctx.get("record_count") or 0)

    return {
        "thread_id": state["thread_id"],
        "run_id": state["run_id"],
        "user_prompt": state["user_prompt"],
        "will_store": {
            "research_summary": _research_summary_line(state.get("research_report")),
            "results_summary": _results_summary_line(state.get("results_report")),
            "record_count_after": prior + 1,
        },
        "storage_mode_default": "compact",
    }


def build_run_summary(
    state: ConductorState,
    *,
    memory_stored: bool = False,
) -> RunSummary:
    """Build terminal ``RunSummary`` from conductor state."""

    research = state.get("research_report")
    results = state.get("results_report")
    top: list[dict[str, Any]] = []

    if research:
        papers = sorted(
            list(research.get("papers") or []),
            key=lambda p: float(p.get("relevance_score", 0)),
            reverse=True,
        )[:3]
        for paper in papers:
            cand = paper.get("candidate") or {}
            top.append(
                {
                    "title": cand.get("title") or "",
                    "relevance_score": paper.get("relevance_score"),
                }
            )

    notes_parts: list[str] = []
    if research and research.get("notes_for_conductor"):
        notes_parts.append(str(research["notes_for_conductor"]))
    if results and results.get("notes_for_conductor"):
        notes_parts.append(str(results["notes_for_conductor"]))
    if state.get("error"):
        notes_parts.append(str(state["error"]))

    return {
        "thread_id": state["thread_id"],
        "run_id": state["run_id"],
        "user_prompt": state["user_prompt"],
        "research_status": research.get("status") if research else None,
        "results_status": results.get("status") if results else None,
        "memory_stored": memory_stored,
        "top_papers": top,
        "ranked_count": len(results.get("ranked_papers") or []) if results else 0,
        "notes": " ".join(notes_parts) or "Run completed.",
    }
