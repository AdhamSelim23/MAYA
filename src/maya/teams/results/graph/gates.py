"""
Human-in-the-loop gate G3 — paper selection before execute.
"""

from __future__ import annotations

from langgraph.types import interrupt

from maya.teams.results.schemas.types import G3ResumePayload, Team2State
from maya.teams.results.validation import apply_g3_resume_fields


def gate_g3(state: Team2State) -> dict[str, object]:
    """
    Pause after validate so the user selects papers to deep-read.

    On resume, receives ``G3ResumePayload`` as the interrupt return value.
    """

    report = state.get("research_report")
    offered = state.get("papers_offered") or []
    if not report:
        raise ValueError("research_report required at G3")

    rejected = list(report.get("rejected_papers") or [])
    if not rejected:
        rejected = [
            e
            for e in (report.get("retrieved_papers") or [])
            if e.get("grader_decision") == "reject"
        ]

    payload: G3ResumePayload = interrupt(
        {
            "kind": "g3",
            "message": "Select papers for full-text analysis.",
            "papers_offered": offered,
            "rejected_papers": rejected,
            "user_prompt": report.get("user_prompt"),
            "extraction_scheme": report.get("extraction_scheme"),
            "max_papers_to_analyze": state.get("max_papers_to_analyze"),
        }
    )
    return apply_g3_resume_fields(payload, offered, report)
