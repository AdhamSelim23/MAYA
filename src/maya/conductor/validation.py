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
from maya.safe_errors import PublicError

# The only fields a browser may send per gate. Anything else, notably
# ``upload_scored_papers``, ``user_upload_pdf_paths`` and ``user_upload_fulltext``, is
# set by the server from its own record of the session: those hold URLs and file
# paths that the server later opens.
_CLIENT_RESUME_KEYS: dict[str, frozenset[str]] = {
    "g1": frozenset(
        {"confirmed", "prompt_variants", "selected_variant_ids", "tags", "extraction_scheme"}
    ),
    "g2": frozenset({"confirmed", "relevance_form"}),
    "g3": frozenset({"confirmed", "selected_candidate_ids"}),
    "g_confirm": frozenset(
        {
            "confirmed",
            "storage_mode",
            "include_research_report",
            "include_results_report",
            "thread_id",
        }
    ),
}


def filter_client_resume_payload(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Keep only the fields a client may set at gate ``kind``."""

    allowed = _CLIENT_RESUME_KEYS.get(kind)
    if allowed is None:
        raise PublicError("This run is not waiting for input.")
    out = {key: value for key, value in payload.items() if key in allowed}
    for key in ("selected_candidate_ids", "selected_variant_ids"):
        value = out.get(key)
        if value is not None and not (
            isinstance(value, list) and all(isinstance(item, str) for item in value)
        ):
            raise PublicError(f"{key} must be a list of ids")
    return out


def validate_thread_id(thread_id: str) -> str:
    """Return a trimmed thread id that is safe in URLs, or raise."""

    tid = (thread_id or "").strip()
    if len(tid) > 128:
        raise PublicError("thread_id must be at most 128 characters")
    if any(ch in "/\\?#" or not ch.isprintable() for ch in tid) or tid in {".", ".."}:
        raise PublicError("thread_id must not contain slashes, ?, # or control characters")
    return tid


def validate_user_prompt(user_prompt: str) -> str:
    """Strip and validate the entry prompt."""

    prompt = (user_prompt or "").strip()
    if not prompt:
        raise PublicError("user_prompt is required")
    return prompt


def require_pending_interrupt(state: ConductorState) -> ConductorInterrupt:
    """Return ``pending_interrupt`` or raise if the run is not waiting."""

    pending = state.get("pending_interrupt")
    if not pending:
        raise PublicError("no pending interrupt on this run")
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
            raise PublicError("G_confirm resume requires 'confirmed' field")
        return pending

    if kind in ("g1", "g2", "g3"):
        if not isinstance(payload, dict):
            raise PublicError("resume payload must be a JSON object")
        return pending

    raise PublicError(f"unsupported interrupt kind: {kind}")


def validate_g_confirm_resume(payload: dict[str, Any]) -> G_confirmResumePayload:
    """
    Validate ``G_confirmResumePayload`` after the memory preview gate.

    When ``confirmed`` is true, at least one include flag must be true
    (default both true when omitted).
    """

    if "confirmed" not in payload:
        raise PublicError("G_confirm resume requires 'confirmed' field")

    confirmed = bool(payload["confirmed"])
    out: G_confirmResumePayload = {"confirmed": confirmed}

    if not confirmed:
        return out

    include_research = bool(payload.get("include_research_report", True))
    include_results = bool(payload.get("include_results_report", True))
    if not include_research and not include_results:
        raise PublicError(
            "when confirmed is true, at least one of "
            "include_research_report / include_results_report must be true"
        )

    mode = payload.get("storage_mode", "compact")
    if mode not in ("full", "compact"):
        raise PublicError("storage_mode must be 'full' or 'compact'")

    out["storage_mode"] = mode  # type: ignore[typeddict-item]
    out["include_research_report"] = include_research
    out["include_results_report"] = include_results

    thread_id = validate_thread_id(str(payload.get("thread_id") or ""))
    if thread_id:
        out["thread_id"] = thread_id

    return out
