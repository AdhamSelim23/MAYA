"""
Human-in-the-loop gates (G1 and G2) using LangGraph ``interrupt``.
"""

from __future__ import annotations

from langgraph.types import interrupt

from maya.teams.research.schemas.types import G1ResumePayload, G2ResumePayload, Team1State
from maya.teams.research.validation import apply_g1_resume_fields, apply_g2_resume_fields


def gate_g1(state: Team1State) -> dict[str, object]:
    """
    Pause after the prompt handler so the user can confirm variants, tags, and scheme.

    On resume, the graph receives a ``G1ResumePayload`` as the interrupt return value.
    """

    payload: G1ResumePayload = interrupt(
        {
            "kind": "g1",
            "message": "Confirm prompt variants, tags, and extraction scheme.",
            "prompt_variants": state.get("prompt_variants") or [],
            "tags": state.get("tags") or [],
            "relevance_form_draft": state.get("relevance_form_draft"),
        }
    )
    return apply_g1_resume_fields(payload, state.get("prompt_variants") or [])


def gate_g2(state: Team1State) -> dict[str, object]:
    """
    Pause before execute so the user can edit the relevance form.

    On resume, receives ``G2ResumePayload``.
    """

    payload: G2ResumePayload = interrupt(
        {
            "kind": "g2",
            "message": "Review and edit the relevance form before search runs.",
            "relevance_form_draft": state.get("relevance_form_draft"),
        }
    )
    return apply_g2_resume_fields(payload)
