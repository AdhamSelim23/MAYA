"""
Compact team reports before persistence and build snippet summaries.
"""

from __future__ import annotations

from typing import Any

from maya.config import get_memory_compact_top_n


def compact_research_report(report: dict[str, Any]) -> dict[str, Any]:
    """
    Shrink a ``ResearchReport`` for memory storage.

    Keeps metadata and top-N papers by ``relevance_score``.
    """

    top_n = get_memory_compact_top_n()
    papers = list(report.get("papers") or [])
    papers_sorted = sorted(
        papers,
        key=lambda p: float(p.get("relevance_score", 0)),
        reverse=True,
    )[:top_n]

    compact_papers = []
    for paper in papers_sorted:
        cand = paper.get("candidate") or {}
        compact_papers.append(
            {
                "candidate": {
                    "candidate_id": cand.get("candidate_id"),
                    "title": cand.get("title"),
                    "doi": cand.get("doi"),
                },
                "relevance_score": paper.get("relevance_score"),
                "scorer_rationale": (paper.get("scorer_rationale") or "")[:300],
                "extracted": paper.get("extracted"),
            }
        )

    return {
        "status": report.get("status"),
        "user_prompt": report.get("user_prompt"),
        "stats": report.get("stats"),
        "notes_for_conductor": report.get("notes_for_conductor"),
        "papers": compact_papers,
        "paper_count_original": len(papers),
    }


def compact_results_report(report: dict[str, Any]) -> dict[str, Any]:
    """
    Shrink a ``ResultsReport`` for memory storage.

    Keeps draft, stats, notes, and top-N ``ranked_papers``.
    """

    top_n = get_memory_compact_top_n()
    ranked = list(report.get("ranked_papers") or [])[:top_n]
    draft = str(report.get("draft_markdown") or "")
    if len(draft) > 4000:
        draft = draft[:4000] + "\n[truncated]"

    return {
        "status": report.get("status"),
        "user_prompt": report.get("user_prompt"),
        "source_research_status": report.get("source_research_status"),
        "papers_analyzed_count": report.get("papers_analyzed_count"),
        "stats": report.get("stats"),
        "notes_for_conductor": report.get("notes_for_conductor"),
        "draft_markdown": draft,
        "ranked_papers": ranked,
        "paper_analyses_summary": (report.get("paper_analyses_summary") or [])[:top_n],
    }


def build_snippet_summary(
    *,
    user_prompt: str,
    research_report: dict[str, Any] | None,
    results_report: dict[str, Any] | None,
) -> str:
    """One-line summary for retrieve snippets and briefing text."""

    parts: list[str] = []
    prompt = (user_prompt or "").strip()
    if prompt:
        parts.append(f"Question: {prompt[:120]}")

    if research_report:
        status = research_report.get("status", "?")
        stats = research_report.get("stats") or {}
        scored = stats.get("scored_count", len(research_report.get("papers") or []))
        parts.append(f"Research {status}, {scored} papers scored.")

    if results_report:
        status = results_report.get("status", "?")
        analyzed = results_report.get("papers_analyzed_count", 0)
        ranked = len(results_report.get("ranked_papers") or [])
        parts.append(f"Results {status}, {analyzed} analyzed, {ranked} ranked.")

    return " ".join(parts) if parts else "Prior run (no summary)."


def build_briefing_text(snippets: list[dict[str, Any]], *, max_snippets: int = 3) -> str:
    """Optional paragraph for Conductor to prepend to prompts (v2)."""

    if not snippets:
        return ""

    lines = ["Prior work in this thread:"]
    for snippet in snippets[:max_snippets]:
        lines.append(f"- {snippet.get('summary', '')}")
    return "\n".join(lines)
