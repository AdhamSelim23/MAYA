"""
Apply G3 resume: derive ``selected_papers`` and move to execute phase.
"""

from __future__ import annotations

from maya.teams.results.schemas.types import G3ResumePayload, Team2State
from maya.teams.results.validation import apply_g3_resume_fields


def run_apply_g3_selection(state: Team2State) -> dict[str, object]:
    """
    After G3 interrupt resume, validate selection and set execute fields.

    Expects ``selected_candidate_ids`` on state (from resume command / CLI).
    """

    report = state.get("research_report")
    offered = state.get("papers_offered")
    if not report or offered is None:
        raise ValueError("research_report and papers_offered required after G3")

    selected_ids = list(state.get("selected_candidate_ids") or [])
    if not selected_ids:
        raise ValueError("selected_candidate_ids required after G3 resume")

    payload: G3ResumePayload = {
        "confirmed": True,
        "selected_candidate_ids": selected_ids,
    }
    return apply_g3_resume_fields(payload, offered, report)
