"""
Keep LLM request payloads under a configurable input budget.

OpenAI-compatible gateways often expose a 64k context window; a single
Researcher call with many PDF sections can exceed that without caps.
"""

from __future__ import annotations

import json
import os
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage


def _content_str(content: Any) -> str:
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


def get_llm_hard_input_tokens() -> int:
    """Gateway hard input cap (e.g. OpenAI-compatible 64000)."""

    raw = os.environ.get("MAYA_LLM_HARD_INPUT_TOKENS", "63000").strip()
    try:
        return max(8000, int(raw))
    except ValueError:
        return 63000


def get_llm_budget_margin_tokens() -> int:
    """Safety margin below the gateway hard cap (tokenizer estimate drift)."""

    raw = os.environ.get("MAYA_LLM_BUDGET_MARGIN_TOKENS", "4000").strip()
    try:
        return max(500, int(raw))
    except ValueError:
        return 4000


def get_llm_max_input_tokens() -> int:
    """Soft cap for estimated input tokens (defaults to hard cap minus margin)."""

    raw = os.environ.get("MAYA_LLM_MAX_INPUT_TOKENS", "").strip()
    if raw:
        try:
            return max(8000, int(raw))
        except ValueError:
            pass
    return max(8000, get_llm_hard_input_tokens() - get_llm_budget_margin_tokens())


def get_chars_per_token_estimate() -> float:
    """Conservative chars/token for dense PDF extraction (tokenizers vary)."""

    raw = os.environ.get("MAYA_CHARS_PER_TOKEN", "2.85").strip()
    try:
        return max(2.0, float(raw))
    except ValueError:
        return 2.85


def get_llm_enforce_max_chars() -> int:
    """Character cap applied before every LLM invoke."""

    hard = get_llm_hard_input_tokens()
    margin = get_llm_budget_margin_tokens()
    soft = get_llm_max_input_tokens()
    effective_tokens = min(soft, hard - margin)
    effective_tokens = max(8000, effective_tokens)
    # Slight pessimism — dense JSON abstracts tokenize shorter than 2.85 chars/token.
    return int(effective_tokens * get_chars_per_token_estimate() * 0.95)


def get_llm_max_input_chars() -> int:
    """Rough character budget for prompt sizing."""

    return get_llm_enforce_max_chars()


def get_researcher_fulltext_char_budget() -> int:
    """
    Max characters for ``full_text`` in one Researcher user message.

    Always bounded so gateway hard limits (e.g. 64k tokens) are not exceeded,
    even when ``MAYA_RESEARCHER_FULLTEXT_UNLIMITED`` skips MCP fetch caps.
    """

    return get_researcher_chunk_section_budget()


RESEARCHER_MESSAGE_OVERHEAD_CHARS = 32000


def get_researcher_chunk_section_budget() -> int:
    """
    Max formatted section text per Researcher LLM call.

    Reserves space for the system prompt, JSON envelope, and user prompt.
    """

    return max(6000, get_llm_enforce_max_chars() - RESEARCHER_MESSAGE_OVERHEAD_CHARS)


def get_max_fulltext_llm_chars() -> int | None:
    """
    Total ``full_text`` budget for one Researcher user message.

    Returns ``None`` when ``MAYA_RESEARCHER_FULLTEXT_UNLIMITED`` is enabled (default).
    """

    from maya.config import researcher_fulltext_unlimited

    if researcher_fulltext_unlimited():
        return None

    raw = os.environ.get("MAYA_MAX_FULLTEXT_LLM_CHARS", "48000").strip()
    try:
        return max(4000, int(raw))
    except ValueError:
        return 48000


def estimate_message_chars(messages: list[BaseMessage]) -> int:
    total = 0
    for msg in messages:
        total += len(_content_str(msg.content))
    return total


def truncate_text(
    text: str, max_len: int, *, marker: str = "\n[truncated for context limit]"
) -> str:
    if max_len <= 0:
        return ""
    if len(text) <= max_len:
        return text
    keep = max_len - len(marker)
    if keep < 1:
        return text[:max_len]
    return text[:keep] + marker


def json_dumps_compact(obj: Any) -> str:
    """JSON without indentation (smaller prompts)."""

    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def is_context_length_error(exc: BaseException) -> bool:
    """True when an LLM provider rejected the request for being too large."""

    text = str(exc).lower()
    needles = (
        "maximum context length",
        "context length",
        "input_tokens",
        "too many tokens",
        "token limit",
    )
    return any(needle in text for needle in needles)


def enforce_message_budget(
    messages: list[BaseMessage],
    *,
    max_chars: int | None = None,
) -> list[BaseMessage]:
    """
      Return a copy of ``messages`` whose total content fits ``max_chars``.

    Truncates the longest ``HumanMessage`` bodies first.
    """

    cap = max_chars if max_chars is not None else get_llm_enforce_max_chars()
    total = estimate_message_chars(messages)
    if total <= cap:
        return list(messages)

    out: list[BaseMessage] = list(messages)
    note = (
        "\n\n[Input truncated to fit model context limit. "
        "Long papers are normally analyzed in multiple passes.]"
    )

    while estimate_message_chars(out) > cap:
        # Find longest human message to shrink.
        best_i = -1
        best_len = 0
        for i, msg in enumerate(out):
            if isinstance(msg, HumanMessage):
                n = len(_content_str(msg.content))
                if n > best_len:
                    best_len = n
                    best_i = i
        if best_i < 0:
            break
        msg = out[best_i]
        content = _content_str(msg.content)
        overflow = estimate_message_chars(out) - cap
        new_len = max(500, len(content) - overflow - len(note))
        out[best_i] = HumanMessage(content=truncate_text(content, new_len) + note)
        if new_len <= 500:
            break

    return out
