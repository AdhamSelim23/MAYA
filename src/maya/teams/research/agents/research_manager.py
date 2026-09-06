"""
Research Manager — plan searches and build the final ``ResearchReport``.
"""

from __future__ import annotations

import logging

from maya.config import get_max_results_per_task
from maya.teams.research.agents.grader import (
    GRADER_JSON_FALLBACK_REASON,
    GRADER_NO_DECISIONS_REASON,
)
from maya.teams.research.agents.scorer import SCORER_JSON_FALLBACK_RATIONALE
from maya.teams.research.search_planning_llm import plan_search_tasks_auto
from maya.teams.research.retrieved_papers import (
    build_retrieved_paper_entries,
    papers_for_handoff,
    rejected_entries,
)
from maya.teams.research.schemas.types import (
    GradedPaper,
    ResearchReport,
    ResearchReportStats,
    ResearchReportStatus,
    ScoredPaper,
    Team1State,
)

logger = logging.getLogger(__name__)


def _count_grader_fallbacks(graded_kept: list[GradedPaper]) -> int:
    return sum(
        1
        for g in graded_kept
        if str(g.get("grader_reason") or "").startswith(
            (GRADER_JSON_FALLBACK_REASON, GRADER_NO_DECISIONS_REASON)
        )
    )


def _count_scorer_fallbacks(scored: list[ScoredPaper]) -> int:
    return sum(
        1
        for s in scored
        if str(s.get("scorer_rationale") or "").startswith(SCORER_JSON_FALLBACK_RATIONALE)
    )


def determine_report_status(
    scored: list[ScoredPaper],
    failed_tasks: list,
    candidates: list,
    graded_kept: list[GradedPaper],
    search_tasks_planned: int,
) -> ResearchReportStatus:
    """
    Pick report status per architecture section E.4.
    """

    if scored:
        if failed_tasks:
            return "partial"
        return "ok"
    if not candidates:
        return "no_results"
    if search_tasks_planned > 0 and len(failed_tasks) >= search_tasks_planned:
        return "no_results"
    # Search succeeded but grading/scoring produced nothing — still show papers in UI.
    return "partial"


def build_research_report(state: Team1State) -> ResearchReport:
    """
    Assemble the structured handoff for Conductor from current state.
    """

    user_prompt = state.get("user_prompt") or ""
    selected_variant_ids = list(state.get("selected_variant_ids") or [])
    tags = list(state.get("tags") or [])
    extraction_scheme = state.get("extraction_scheme")
    relevance_form = state.get("relevance_form")
    if not extraction_scheme or not relevance_form:
        raise ValueError("extraction_scheme and relevance_form required for report")

    scored = list(state.get("scored") or [])
    scored_sorted = sorted(scored, key=lambda p: p.get("relevance_score", 0), reverse=True)

    failed_tasks = list(state.get("failed_tasks") or [])
    candidates = list(state.get("candidates") or [])
    graded_kept = list(state.get("graded_kept") or [])
    rejected = list(state.get("rejected") or [])
    search_tasks = list(state.get("search_tasks") or [])

    retrieved_raw = state.get("candidates_retrieved_count")
    if retrieved_raw is None:
        retrieved_raw = len(candidates)

    grader_fallbacks = _count_grader_fallbacks(graded_kept)
    scorer_fallbacks = _count_scorer_fallbacks(scored_sorted)

    stats: ResearchReportStats = {
        "search_tasks_planned": len(search_tasks),
        "search_tasks_failed": len(failed_tasks),
        "candidates_retrieved": int(retrieved_raw),
        "candidates_after_dedupe": len(candidates),
        "graded_kept": len(graded_kept),
        "graded_rejected": len(rejected),
        "scored_count": len(scored_sorted),
        "grader_json_fallbacks": grader_fallbacks,
        "scorer_json_fallbacks": scorer_fallbacks,
    }

    if grader_fallbacks or scorer_fallbacks:
        logger.warning(
            "Run had degraded LLM outcomes: %d grader fallback(s), %d scorer fallback(s) "
            "— results may be less reliable",
            grader_fallbacks,
            scorer_fallbacks,
        )

    status = determine_report_status(
        scored_sorted,
        failed_tasks,
        candidates,
        graded_kept,
        len(search_tasks),
    )

    notes = (
        f"Planned {stats['search_tasks_planned']} searches; "
        f"retrieved {stats['candidates_retrieved']} papers "
        f"({stats['candidates_after_dedupe']} after dedupe); "
        f"kept {stats['graded_kept']}, scored {stats['scored_count']}."
    )
    if failed_tasks:
        notes += f" {len(failed_tasks)} search task(s) failed."
    if grader_fallbacks or scorer_fallbacks:
        notes += (
            f" Degraded: {grader_fallbacks} grader and {scorer_fallbacks} scorer "
            "JSON fallback(s)."
        )

    diagnostics = list(state.get("search_diagnostics") or [])
    retrieved_entries = build_retrieved_paper_entries(
        candidates,
        rejected=rejected,
        graded_kept=graded_kept,
        scored=scored_sorted,
    )
    handoff_papers = papers_for_handoff(scored_sorted, retrieved_entries)

    return {
        "status": status,
        "user_prompt": user_prompt,
        "selected_variant_ids": selected_variant_ids,
        "tags": tags,
        "extraction_scheme": extraction_scheme,
        "relevance_form": relevance_form,
        "papers": handoff_papers,
        "retrieved_papers": retrieved_entries,
        "rejected_papers": rejected_entries(retrieved_entries),
        "stats": stats,
        "failed_tasks": failed_tasks,
        "notes_for_conductor": notes,
        "search_diagnostics": diagnostics,
    }


def run_research_manager_plan(state: Team1State) -> dict[str, object]:
    """
    Execute subgraph entry: build ``search_tasks`` after setup is approved.
    """

    variants = state.get("selected_variants") or []
    tags = state.get("tags") or []
    user_prompt = (state.get("user_prompt") or "").strip()
    if not user_prompt:
        raise ValueError("user_prompt required for planning")

    max_per_task = state.get("max_results_per_task") or get_max_results_per_task()
    tasks, count, usage_events = plan_search_tasks_auto(
        variants,
        tags,
        user_prompt,
        rq_type=str(state.get("rq_type") or ""),
        rq_facets=state.get("rq_facets"),
        max_results_per_task=max_per_task,
    )

    out: dict[str, object] = {
        "search_tasks": tasks,
        "searcher_count": count,
        "max_results_per_task": max_per_task,
        "phase": "execute",
    }
    if usage_events:
        out["token_usage_events"] = usage_events
    return out


def run_research_manager_report(state: Team1State) -> dict[str, object]:
    """Execute subgraph exit: build ``team_report`` and mark phase done."""

    report = build_research_report(state)
    return {
        "team_report": report,
        "phase": "done",
    }
