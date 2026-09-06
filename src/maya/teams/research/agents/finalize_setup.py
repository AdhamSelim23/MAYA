"""
Finalize setup — prepare for G2 (relevance form review).
"""

from __future__ import annotations

from maya.teams.research.schemas.types import Team1State


def run_finalize_relevance_form(state: Team1State) -> dict[str, object]:
    """
    After scheme application, stop at G2 so the user can edit the relevance form.

    Keeps ``relevance_form_draft`` unchanged; user approves at G2 resume.
    """

    if not state.get("relevance_form_draft"):
        raise ValueError("relevance_form_draft is required before G2")
    return {"phase": "await_g2"}
