"""
Conductor input validation and resume routing helpers.
"""

from __future__ import annotations

from typing import Any

from maya.conductor.schemas.types import (
    ConductorInterrupt,
    ConductorState,
    G_confirmResumePayload,
)


def validate_user_prompt(user_prompt: str) -> str:
    """Strip and validate the entry prompt."""

    prompt = (user_prompt or "").strip()
    if not prompt:
        raise ValueError("user_prompt is required")
    return prompt


def require_pending_interrupt(state: ConductorState) -> ConductorInterrupt:
    """Return ``pending_interrupt`` or raise if the run is not waiting."""

    pending = state.get("pending_interrupt")
    if not pending:
        raise ValueError("no pending interrupt on this run")
    return pending


def validate_resume_matches_interrupt(
    state: ConductorState,
    payload: dict[str, Any],
) -> ConductorInterrupt:
    """
    Ensure resume is allowed for the current gate.

    For team gates, any non-empty payload dict is accepted (team validators apply).
    """

    pending = require_pending_interrupt(state)
    kind = pending["kind"]

    if kind == "g_confirm":
        if "confirmed" not in payload:
            raise ValueError("G_confirm resume requires 'confirmed' field")
        return pending

    if kind in ("g1", "g2", "g3"):
        if not isinstance(payload, dict):
            raise ValueError("resume payload must be a JSON object")
        return pending

    raise ValueError(f"unsupported interrupt kind: {kind}")


def validate_g_confirm_resume(payload: dict[str, Any]) -> G_confirmResumePayload:
    """
    Validate ``G_confirmResumePayload`` after the memory preview gate.

    When ``confirmed`` is true, at least one include flag must be true
    (default both true when omitted).
    """

    if "confirmed" not in payload:
        raise ValueError("G_confirm resume requires 'confirmed' field")

    confirmed = bool(payload["confirmed"])
    out: G_confirmResumePayload = {"confirmed": confirmed}

    if not confirmed:
        return out

    include_research = bool(payload.get("include_research_report", True))
    include_results = bool(payload.get("include_results_report", True))
    if not include_research and not include_results:
        raise ValueError(
            "when confirmed is true, at least one of "
            "include_research_report / include_results_report must be true"
        )

    mode = payload.get("storage_mode", "compact")
    if mode not in ("full", "compact"):
        raise ValueError("storage_mode must be 'full' or 'compact'")

    out["storage_mode"] = mode  # type: ignore[typeddict-item]
    out["include_research_report"] = include_research
    out["include_results_report"] = include_results

    thread_id = str(payload.get("thread_id") or "").strip()
    if thread_id:
        if len(thread_id) > 128:
            raise ValueError("thread_id must be at most 128 characters")
        out["thread_id"] = thread_id

    return out
