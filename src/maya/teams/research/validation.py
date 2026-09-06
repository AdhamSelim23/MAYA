"""
Validate G1/G2 resume payloads and related Team 1 inputs.

All validators raise ``ValueError`` with a short message on failure.
"""

from __future__ import annotations

from maya.config import get_max_results_per_task
from maya.teams.research.schemas.types import (
    ExtractionScheme,
    G1ResumePayload,
    G2ResumePayload,
    PromptVariant,
    RelevanceForm,
    Team1Phase,
    derive_selected_variants,
)

# G2 weights must sum to 1.0 within this tolerance (strict validation).
_WEIGHT_SUM_TOLERANCE = 0.01


def validate_extraction_scheme(scheme: ExtractionScheme) -> None:
    """
    Check that the user-provided extraction scheme is usable.

    - At least one field.
    - Field keys are unique.
    - Enum fields include ``enum_values``.
    """

    fields = scheme.get("fields") or []
    if not fields:
        raise ValueError("extraction_scheme must have at least one field")

    seen_keys: set[str] = set()
    for field in fields:
        key = field.get("key", "").strip()
        if not key:
            raise ValueError("each extraction field must have a non-empty key")
        if key in seen_keys:
            raise ValueError(f"duplicate extraction field key: {key}")
        seen_keys.add(key)

        field_type = field.get("type")
        if field_type == "enum":
            enum_values = field.get("enum_values")
            if not enum_values:
                raise ValueError(
                    f"enum field '{key}' must include non-empty enum_values"
                )


def normalize_prompt_variants(raw: object) -> list[PromptVariant]:
    """Validate and normalize a prompt_variants list from the GUI."""

    if not isinstance(raw, list) or len(raw) < 1:
        raise ValueError("prompt_variants must be a non-empty list")

    variants: list[PromptVariant] = []
    seen_ids: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each prompt_variant must be an object")
        vid = str(item.get("id", "")).strip()
        if not vid or vid in seen_ids:
            raise ValueError("prompt_variants need unique non-empty id values")
        seen_ids.add(vid)
        interpretation_text = str(item.get("interpretation_text", "")).strip()
        if not interpretation_text:
            raise ValueError(f"interpretation_text required for variant {vid}")
        variants.append(
            {
                "id": vid,
                "label": str(item.get("label", "")).strip() or vid,
                "interpretation_text": interpretation_text,
            }
        )
    return variants


def resolve_g1_prompt_variants(
    payload: G1ResumePayload,
    state_prompt_variants: list[PromptVariant],
) -> list[PromptVariant]:
    """Use GUI-supplied variants when present; otherwise keep graph state."""

    if payload.get("prompt_variants") is not None:
        return normalize_prompt_variants(payload["prompt_variants"])
    return list(state_prompt_variants)


def validate_g1_resume(
    payload: G1ResumePayload,
    state_prompt_variants: list[PromptVariant],
) -> list[PromptVariant]:
    """
    Validate the user's G1 resume before continuing setup.

    Requires confirmation, at least one known variant id, non-empty tags,
    and a valid extraction scheme. Returns the resolved variant list.
    """

    if not payload.get("confirmed"):
        raise ValueError("G1 resume must have confirmed=true")

    prompt_variants = resolve_g1_prompt_variants(payload, state_prompt_variants)

    selected_ids = payload.get("selected_variant_ids") or []
    if len(selected_ids) < 1:
        raise ValueError("select at least one prompt variant at G1")

    known_ids = {v["id"] for v in prompt_variants}
    for vid in selected_ids:
        if vid not in known_ids:
            raise ValueError(f"unknown prompt variant id: {vid}")

    tags = payload.get("tags") or []
    if len(tags) < 1:
        raise ValueError("tags must be a non-empty list at G1")

    for tag in tags:
        if not tag.get("id", "").strip():
            raise ValueError("each tag must have a non-empty id")

    validate_extraction_scheme(payload["extraction_scheme"])
    return prompt_variants


def validate_g2_resume(payload: G2ResumePayload) -> None:
    """
    Validate the user's G2 resume (approved relevance form).

    Criteria must be non-empty and weights must sum to ~1.0.
    """

    form = payload.get("relevance_form")
    if not form:
        raise ValueError("G2 resume must include relevance_form")

    criteria = form.get("criteria") or []
    if not criteria:
        raise ValueError("relevance_form must have at least one criterion")

    total_weight = sum(c.get("weight", 0.0) for c in criteria)
    if abs(total_weight - 1.0) > _WEIGHT_SUM_TOLERANCE:
        raise ValueError(
            f"relevance criterion weights must sum to 1.0 (got {total_weight:.4f})"
        )

    seen_ids: set[str] = set()
    for criterion in criteria:
        cid = criterion.get("id", "").strip()
        if not cid:
            raise ValueError("each relevance criterion must have a non-empty id")
        if cid in seen_ids:
            raise ValueError(f"duplicate relevance criterion id: {cid}")
        seen_ids.add(cid)


def validate_search_task_limit(limit: int) -> None:
    """Ensure a search task limit is within configured bounds."""

    max_allowed = get_max_results_per_task()
    if limit < 1:
        raise ValueError("search task limit must be at least 1")
    if limit > max_allowed:
        raise ValueError(
            f"search task limit {limit} exceeds max {max_allowed} "
            f"(MAYA_MAX_RESULTS_PER_TASK)"
        )


def apply_g1_resume_fields(
    payload: G1ResumePayload,
    state_prompt_variants: list[PromptVariant],
) -> dict[str, object]:
    """
    Return state field updates after a valid G1 resume.

    Call ``validate_g1_resume`` first (or rely on this function doing it).

    Sets selected variants, tags, extraction scheme, and moves phase toward G2.
    """

    prompt_variants = validate_g1_resume(payload, state_prompt_variants)
    return {
        "prompt_variants": prompt_variants,
        "selected_variant_ids": list(payload["selected_variant_ids"]),
        "selected_variants": derive_selected_variants(
            prompt_variants, payload["selected_variant_ids"]
        ),
        "tags": list(payload["tags"]),
        "extraction_scheme": payload["extraction_scheme"],
        "phase": "await_g2",
    }


def apply_g2_resume_fields(payload: G2ResumePayload) -> dict[str, object]:
    """
    Return state field updates after a valid G2 resume.

    Approved form is copied to ``relevance_form``; phase becomes ``execute``.
    """

    validate_g2_resume(payload)
    return {
        "relevance_form": payload["relevance_form"],
        "phase": "execute",
    }


def validate_phase_transition(current: Team1Phase, new: Team1Phase) -> None:
    """
    Optional guard for allowed phase changes (simple linear flow).

    ASSUMPTION: strict setup order; execute and done are not validated here yet.
    """

    allowed: dict[Team1Phase, list[Team1Phase]] = {
        "setup": ["await_g1"],
        "await_g1": ["await_g2"],
        "await_g2": ["execute"],
        "execute": ["done"],
        "done": [],
    }
    if new not in allowed.get(current, []):
        raise ValueError(f"invalid phase transition: {current} -> {new}")
