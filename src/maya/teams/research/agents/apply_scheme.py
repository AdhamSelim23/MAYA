"""
Apply extraction scheme — map tags to scheme fields after G1.
"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from maya.teams.research.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
    usage_patch,
)
from maya.teams.research.schemas.types import ExtractionScheme, Tag, Team1State

APPLY_SCHEME_SYSTEM = SystemMessage(
    content=(
        "You align literature search tags with a fixed extraction scheme. "
        "Respond with JSON only:\n"
        '{"tags": [{"id": "...", "label": "...", "description": "...", '
        '"search_terms": ["..."], "maps_to_field": "field_key_or_null"}]}\n'
        "Rules:\n"
        "- Return the same tag ids as input; do not add or remove tags.\n"
        "- maps_to_field must be one of the scheme field keys or null.\n"
        "- Do not add new scheme fields."
    )
)


def _build_user_message(tags: list[Tag], scheme: ExtractionScheme) -> str:
    """Pack tags and scheme for the model."""

    payload = {
        "tags": tags,
        "extraction_scheme": scheme,
    }
    return json.dumps(payload, indent=2)


def apply_scheme_to_tags(
    tags: list[Tag],
    extraction_scheme: ExtractionScheme,
    *,
    model=None,
) -> list[Tag]:
    """
    Map each tag to ``maps_to_field`` using the LLM (or injected model in tests).
    """

    llm = model or make_chat_model()
    scheme_keys = {f["key"] for f in extraction_scheme.get("fields", [])}
    original_ids = {t["id"] for t in tags}

    data, usage_events = invoke_json_with_retry(
        llm,
        [
            APPLY_SCHEME_SYSTEM,
            HumanMessage(content=_build_user_message(tags, extraction_scheme)),
        ],
        agent_id="apply_scheme",
    )

    # Validate maps_to_field against scheme keys
    parsed_tags: list[Tag] = []
    raw_tags = data.get("tags")
    if not isinstance(raw_tags, list):
        raise ValueError("response must include tags list")

    seen: set[str] = set()
    id_to_input = {t["id"]: t for t in tags}
    for item in raw_tags:
        if not isinstance(item, dict):
            raise ValueError("each tag must be an object")
        tid = str(item.get("id", "")).strip()
        if tid not in original_ids or tid in seen:
            raise ValueError("tag ids must match input exactly once")
        seen.add(tid)
        base = id_to_input[tid]
        maps = item.get("maps_to_field")
        maps_str: str | None = None
        if maps is not None and str(maps).lower() != "null" and str(maps).strip():
            maps_str = str(maps).strip()
            if maps_str not in scheme_keys:
                maps_str = None
        tag: Tag = {
            "id": tid,
            "label": str(item.get("label", "")).strip() or base["label"],
            "description": str(item.get("description", "")).strip() or base["description"],
            "search_terms": base.get("search_terms") or [],
            "maps_to_field": maps_str,
        }
        parsed_tags.append(tag)

    if seen != original_ids:
        raise ValueError("tag ids must match input exactly")
    return parsed_tags, usage_events


def run_apply_extraction_scheme(
    state: Team1State,
    *,
    model=None,
) -> dict[str, object]:
    """
    Post-G1 node: set ``maps_to_field`` on tags using the user's extraction scheme.
    """

    tags = state.get("tags") or []
    scheme = state.get("extraction_scheme")
    if not tags:
        raise ValueError("tags required before apply_extraction_scheme")
    if not scheme:
        raise ValueError("extraction_scheme required before apply_extraction_scheme")

    updated, usage_events = apply_scheme_to_tags(tags, scheme, model=model)
    return {"tags": updated, **usage_patch(usage_events)}
