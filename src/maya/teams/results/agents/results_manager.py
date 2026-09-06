"""
Results Manager — plan analysis tasks (deterministic).
"""

from __future__ import annotations

from maya.config import get_max_papers_per_task
from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.planning import plan_analysis_tasks_with_count
from maya.teams.results.schemas.types import (
    ResultsReport,
    ResultsReportStats,
    Team2State,
)


def build_skipped_results_report(report: ResearchReport) -> ResultsReport:
    """Minimal ``ResultsReport`` when Team 1 had nothing to analyze."""

    offered = len(report.get("papers") or [])
    return {
        "status": "skipped",
        "user_prompt": report.get("user_prompt") or "",
        "source_research_status": report.get("status") or "no_results",
        "selected_candidate_ids": [],
        "papers_analyzed_count": 0,
        "ranked_papers": [],
        "draft_markdown": "",
        "paper_analyses_summary": [],
        "stats": {
            "papers_offered": offered,
            "papers_selected": 0,
            "analysis_tasks_planned": 0,
            "analysis_tasks_failed": 0,
            "papers_analyzed_ok": 0,
            "papers_analyzed_partial": 0,
            "papers_analyzed_failed": 0,
            "total_highlights": 0,
        },
        "failed_tasks": [],
        "notes_for_conductor": (
            "Team 2 skipped: Team 1 returned no papers or no_results status."
        ),
    }


def run_results_manager_plan(state: Team2State) -> dict[str, object]:
    """
    Execute subgraph entry: build ``analysis_tasks`` after G3 selection.
    """

    selected = list(state.get("selected_papers") or [])
    if not selected:
        raise ValueError("selected_papers required for planning")

    per_task = state.get("max_papers_per_task") or get_max_papers_per_task()
    tasks, count = plan_analysis_tasks_with_count(
        selected,
        max_papers_per_task=per_task,
    )

    return {
        "analysis_tasks": tasks,
        "researcher_count": count,
        "max_papers_per_task": per_task,
        "phase": "execute",
    }
