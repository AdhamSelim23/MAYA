"""
Small helpers for agents that expect JSON from the LLM.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from maya.config import make_chat_model as _make_chat_model_from_config
from maya.llm_budget import (
    enforce_message_budget,
    get_llm_enforce_max_chars,
    is_context_length_error,
)
from maya.llm_usage import (
    TeamId,
    TokenUsageEvent,
    make_usage_event,
    state_update_from_events,
)


# Reasoning wrappers from some OpenAI-compatible gateways (e.g. UTM grading LLM).
_THINKING_BLOCK_RE = re.compile(
    r"<think>[\s\S]*?</think>"
    r"|<thinking>[\s\S]*?</thinking>",
    re.IGNORECASE,
)
_THINKING_CLOSE_TAGS = (
    "</think>",
    "</thinking>",
)


def llm_content_to_str(content: Any) -> str:
    """Normalize ``AIMessage.content`` to a single string."""

    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return str(content)


def strip_thinking_blocks(text: str) -> str:
    """Remove model reasoning blocks that precede the actual answer."""

    stripped = _THINKING_BLOCK_RE.sub("", text)
    lowered = stripped.lower()
    last_end = -1
    last_len = 0
    for tag in _THINKING_CLOSE_TAGS:
        idx = lowered.rfind(tag)
        if idx > last_end:
            last_end = idx
            last_len = len(tag)
    if last_end >= 0:
        stripped = stripped[last_end + last_len :]
    return stripped.strip()


def strip_json_fence(text: str) -> str:
    """Remove optional ```json ... ``` wrapper from model output."""

    stripped = text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _extract_json_snippet(cleaned: str) -> str:
    """Return the first complete JSON object or array substring."""

    starts = [i for i in (cleaned.find("["), cleaned.find("{")) if i >= 0]
    if not starts:
        raise ValueError("no JSON object found in model output")
    start = min(starts)
    try:
        _obj, end = json.JSONDecoder().raw_decode(cleaned, start)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    return cleaned[start:end]


def prepare_llm_text_for_json(raw_text: str) -> str:
    """
    Strip reasoning blocks and markdown fences, then isolate a JSON object.

    Some gateways return ``<think>…</think>`` followed by
    raw JSON without fences; ``json.loads`` on the full string then fails.
    """

    cleaned = strip_json_fence(strip_thinking_blocks(raw_text))
    if not cleaned:
        raise ValueError("model returned empty content")
    return _extract_json_snippet(cleaned)


def _normalize_root_json(data: Any) -> dict[str, Any]:
    """Accept a root object or a list of decision/score rows from the model."""

    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        if not data or not all(isinstance(item, dict) for item in data):
            raise ValueError("JSON must be an object")
        if any("decision" in item for item in data):
            return {"decisions": data}
        if any("relevance_score" in item or "criterion_scores" in item for item in data):
            return {"scores": data}
        if all("candidate_id" in item for item in data):
            return {"decisions": data}
        raise ValueError("JSON must be an object")
    raise ValueError("JSON must be an object")


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from model text."""

    try:
        data = json.loads(prepare_llm_text_for_json(raw_text))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    return _normalize_root_json(data)


def make_chat_model() -> ChatOpenAI:
    """Default chat model for Team 1 agents (honours ``.env`` / OPENAI_* vars)."""

    return _make_chat_model_from_config()


def invoke_json_with_retry(
    llm: ChatOpenAI,
    messages: list,
    *,
    agent_id: str,
    team: TeamId = "team1",
    retries: int = 2,
    enforce_budget: bool = True,
) -> tuple[dict[str, Any], list[TokenUsageEvent]]:
    """
    Call the model and parse a JSON object, retrying once on parse errors.

    Returns parsed JSON and usage events (one per completion, including retries).
    """

    last_error: Exception | None = None
    base_messages = list(messages)
    working_messages = list(messages)
    events: list[TokenUsageEvent] = []
    budget_scale = 1.0
    for attempt in range(retries + 1):
        if enforce_budget:
            cap = max(4000, int(get_llm_enforce_max_chars() * budget_scale))
            working_messages = enforce_message_budget(base_messages, max_chars=cap)
        try:
            reply = llm.invoke(working_messages)
        except Exception as exc:
            last_error = exc
            if enforce_budget and is_context_length_error(exc) and attempt < retries:
                budget_scale *= 0.75
                continue
            raise
        events.append(
            make_usage_event(
                agent_id,
                team,
                reply,
                prompt_messages=working_messages,
            )
        )
        text = llm_content_to_str(reply.content)
        try:
            return parse_json_object(text), events
        except ValueError as exc:
            last_error = exc
            if attempt < retries:
                working_messages = list(working_messages)
                working_messages.append(reply)
                working_messages.append(
                    HumanMessage(
                        content=f"Invalid JSON: {exc}. Reply with corrected JSON only."
                    )
                )
                base_messages = working_messages
            continue
    if last_error is not None:
        raise last_error
    raise ValueError("LLM JSON call failed")


def usage_patch(events: list[TokenUsageEvent]) -> dict[str, list[TokenUsageEvent]]:
    """Attach usage events to a LangGraph node return dict."""

    return state_update_from_events(events)
