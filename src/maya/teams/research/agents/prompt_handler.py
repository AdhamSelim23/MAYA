"""
Prompt handler — first setup step (variants, tags, relevance form draft).

Does not search or score papers. Output stops at G1 for user confirmation.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from maya.config import make_chat_model
from maya.llm_usage import make_usage_event, state_update_from_events
from maya.teams.research.agents._llm_json import llm_content_to_str, parse_json_object
from maya.teams.research.grader_policy import (
    default_rq_facets,
    infer_rq_type,
    normalize_rq_facets,
)
from maya.teams.research.schemas.types import (
    PromptVariant,
    RelevanceForm,
    RqFacet,
    Tag,
    Team1State,
)

# System instructions aligned with architecture doc section D.1.
PROMPT_HANDLER_SYSTEM = SystemMessage(
    content=(
        "You are the Prompt Handler for an academic literature search team. "
        "Given the user's research question, respond with JSON only (no markdown), "
        "using this exact shape:\n"
        "{\n"
        '  "prompt_variants": [\n'
        '    {"id": "v_1", "label": "short label", "interpretation_text": "..."}\n'
        "  ],\n"
        '  "tags": [\n'
        '    {"id": "tag_1", "label": "...", "description": "...", "search_terms": ["word1"]}\n'
        "  ],\n"
        '  "rq_type": "mapping" | "causal" | "methodological" | "descriptive",\n'
        '  "rq_facets": [\n'
        '    {"id": "topic", "label": "...", "description": "..."}\n'
        "  ],\n"
        '  "relevance_form_draft": {\n'
        '    "criteria": [\n'
        '      {"id": "c_1", "name": "...", "description": "...", '
        '"weight": 0.4, "scoring_guide": "0=..., 1=..."}\n'
        "    ],\n"
        '    "total_score_formula": "weighted_sum"\n'
        "  }\n"
        "}\n"
        "Rules:\n"
        "- Provide 3 to 5 prompt_variants with distinct ids and interpretations "
        "(narrower, broader, methods-focused, etc.).\n"
        "- Provide 3 to 8 tags with search_terms useful for database search.\n"
        "- rq_type: classify the research question shape (mapping for surveys/landscapes).\n"
        "- rq_facets: 3 to 5 facets (topic, population/setting, method, context/background).\n"
        "- relevance_form_draft: 3 to 5 criteria; weights must sum to 1.0; include one "
        "low-weight criterion for context/enabling background when appropriate.\n"
        "- Do not invent extraction scheme fields (user supplies those at G1).\n"
        "- Be concise."
    )
)


def _validate_handler_payload(
    data: dict[str, Any],
    *,
    user_prompt: str = "",
) -> tuple[
    list[PromptVariant],
    list[Tag],
    RelevanceForm,
    str,
    list[RqFacet],
]:
    """
    Check required fields and basic shapes before writing state.

    Raises ValueError with a clear message when invalid.
    """

    variants_raw = data.get("prompt_variants")
    tags_raw = data.get("tags")
    form_raw = data.get("relevance_form_draft")

    if not isinstance(variants_raw, list) or len(variants_raw) < 3:
        raise ValueError("prompt_variants must be a list of at least 3 items")
    if not isinstance(tags_raw, list) or len(tags_raw) < 1:
        raise ValueError("tags must be a non-empty list")
    if not isinstance(form_raw, dict):
        raise ValueError("relevance_form_draft must be an object")

    variants: list[PromptVariant] = []
    seen_variant_ids: set[str] = set()
    for item in variants_raw:
        if not isinstance(item, dict):
            raise ValueError("each prompt_variant must be an object")
        vid = str(item.get("id", "")).strip()
        if not vid or vid in seen_variant_ids:
            raise ValueError("prompt_variants need unique non-empty id values")
        seen_variant_ids.add(vid)
        variants.append(
            {
                "id": vid,
                "label": str(item.get("label", "")).strip() or vid,
                "interpretation_text": str(item.get("interpretation_text", "")).strip(),
            }
        )
        if not variants[-1]["interpretation_text"]:
            raise ValueError(f"interpretation_text required for variant {vid}")

    tags: list[Tag] = []
    seen_tag_ids: set[str] = set()
    for item in tags_raw:
        if not isinstance(item, dict):
            raise ValueError("each tag must be an object")
        tid = str(item.get("id", "")).strip()
        if not tid or tid in seen_tag_ids:
            raise ValueError("tags need unique non-empty id values")
        seen_tag_ids.add(tid)
        terms_raw = item.get("search_terms") or []
        if not isinstance(terms_raw, list):
            terms_raw = []
        search_terms = [str(t).strip() for t in terms_raw if str(t).strip()]
        tags.append(
            {
                "id": tid,
                "label": str(item.get("label", "")).strip() or tid,
                "description": str(item.get("description", "")).strip(),
                "search_terms": search_terms,
            }
        )

    criteria_raw = form_raw.get("criteria")
    if not isinstance(criteria_raw, list) or len(criteria_raw) < 1:
        raise ValueError("relevance_form_draft.criteria must be non-empty")

    criteria = []
    total_weight = 0.0
    for item in criteria_raw:
        if not isinstance(item, dict):
            raise ValueError("each criterion must be an object")
        cid = str(item.get("id", "")).strip()
        if not cid:
            raise ValueError("each criterion needs an id")
        weight = float(item.get("weight", 0))
        total_weight += weight
        criteria.append(
            {
                "id": cid,
                "name": str(item.get("name", "")).strip() or cid,
                "description": str(item.get("description", "")).strip(),
                "weight": weight,
                "scoring_guide": str(item.get("scoring_guide", "")).strip(),
            }
        )

    if abs(total_weight - 1.0) > 0.05:
        raise ValueError(
            f"relevance_form_draft weights should sum to ~1.0 (got {total_weight:.3f})"
        )

    relevance_form: RelevanceForm = {
        "criteria": criteria,
        "total_score_formula": str(
            form_raw.get("total_score_formula", "weighted_sum")
        ).strip()
        or "weighted_sum",
    }

    rq_type_raw = str(data.get("rq_type") or "").strip().lower()
    if rq_type_raw not in ("mapping", "causal", "methodological", "descriptive"):
        rq_type_raw = infer_rq_type(user_prompt)
    rq_facets = normalize_rq_facets(data.get("rq_facets") or default_rq_facets())

    return variants, tags, relevance_form, rq_type_raw, rq_facets


def run_prompt_handler(
    state: Team1State,
    *,
    model: ChatOpenAI | None = None,
) -> dict[str, object]:
    """
    Run the prompt handler node: draft setup artifacts and stop at G1.

    Args:
        state: Must include ``user_prompt``.
        model: Optional injected model (for tests).

    Returns:
        Partial state update: variants, tags, relevance draft, phase ``await_g1``.

    Raises:
        ValueError: empty prompt or invalid model JSON (after one retry).
    """

    user_prompt = (state.get("user_prompt") or "").strip()
    if not user_prompt:
        raise ValueError("user_prompt is required for the prompt handler")

    llm = model or make_chat_model()
    messages = [
        PROMPT_HANDLER_SYSTEM,
        HumanMessage(content=user_prompt),
    ]

    last_error: ValueError | None = None
    usage_events = []
    for attempt in range(2):
        reply = llm.invoke(messages)
        usage_events.append(
            make_usage_event(
                "prompt_handler",
                "team1",
                reply,
                prompt_messages=messages,
            )
        )
        text = llm_content_to_str(reply.content)
        try:
            data = parse_json_object(text)
            variants, tags, relevance_form, rq_type, rq_facets = _validate_handler_payload(
                data,
                user_prompt=user_prompt,
            )
            return {
                "prompt_variants": variants,
                "tags": tags,
                "relevance_form_draft": relevance_form,
                "rq_type": rq_type,
                "rq_facets": rq_facets,
                "phase": "await_g1",
                **state_update_from_events(usage_events),
            }
        except ValueError as exc:
            msg = str(exc)
            if msg.startswith(("invalid JSON", "no JSON", "model returned empty", "JSON must")):
                last_error = ValueError(
                    f"prompt handler returned invalid JSON: {exc}"
                )
            else:
                last_error = exc
            if attempt == 0:
                # Ask the model once more to fix JSON.
                messages.append(reply)
                messages.append(
                    HumanMessage(
                        content=(
                            f"Your previous response was invalid: {exc}. "
                            "Reply with corrected JSON only."
                        )
                    )
                )
            continue

    raise last_error or ValueError("prompt handler failed")
