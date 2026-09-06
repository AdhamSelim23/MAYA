"""
Setup entry: validate Team 1 report and prepare G3 offer list (or skip).
"""

from __future__ import annotations

from maya.config import get_max_papers_to_analyze
from maya.teams.results.agents.results_manager import build_skipped_results_report
from maya.teams.results.schemas.types import Team2State
from maya.teams.results.validation import apply_prepare_fields


def run_validate_setup(state: Team2State) -> dict[str, object]:
    """
    Validate ``research_report`` and set ``papers_offered`` or skip to ``done``.
    """

    report = state.get("research_report")
    if not report:
        raise ValueError("research_report is required on state")

    raw_cap = state.get("max_papers_to_analyze")
    if raw_cap is None:
        max_papers = get_max_papers_to_analyze()
    elif int(raw_cap) < 1:
        max_papers = None
    else:
        max_papers = int(raw_cap)
    updates = apply_prepare_fields(report, max_papers=max_papers)
    updates["max_papers_to_analyze"] = max_papers if max_papers is not None else 0

    if updates.get("phase") == "done":
        updates["team_report"] = build_skipped_results_report(report)

    return updates
