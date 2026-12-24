"""
Test LLM settings with a live chat request before persisting them.
"""

from __future__ import annotations

import os
from typing import Any

from langchain_core.messages import HumanMessage

from maya.safe_errors import report

_PROBE_MESSAGE = "Reply with the single word OK."


def _response_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, str):
                parts.append(block)
        return " ".join(part.strip() for part in parts if part.strip()).strip()
    return str(content or "").strip()


def _probe_timeout_sec() -> float:
    raw = os.environ.get("MAYA_LLM_PROBE_TIMEOUT_SEC", "20").strip()
    try:
        return max(5.0, min(60.0, float(raw)))
    except ValueError:
        return 20.0


def _make_probe_chat_model(settings: dict[str, Any]):
    """Build a chat model with a short timeout and no retries for connection tests."""

    from langchain_openai import ChatOpenAI

    from maya.config import build_chat_openai_kwargs

    kwargs = build_chat_openai_kwargs(settings)
    # A connection test must fail fast: bound the wait and skip retry backoff so a
    # wrong base URL / key returns an error instead of hanging for minutes.
    kwargs["timeout"] = _probe_timeout_sec()
    kwargs["max_retries"] = 0
    return ChatOpenAI(**kwargs)


def probe_llm_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """
    Send one minimal chat message using the given settings.

    The model is built from ``settings`` alone; the environment is neither changed
    nor consulted, so concurrent probes can not see each other's keys. The reply
    text is not returned: it comes from whatever server the base URL points at.

    Returns ``{ok, model, message}``.
    """

    model = str(settings.get("model") or "").strip()
    try:
        llm = _make_probe_chat_model(settings)
        reply = llm.invoke([HumanMessage(content=_PROBE_MESSAGE)])
    except Exception as exc:
        return {
            "ok": False,
            "model": model,
            "message": "LLM connection test failed: "
            + report("llm probe failed", exc, fallback="the request could not be completed."),
        }

    text = _response_text(getattr(reply, "content", reply))
    if not text:
        return {
            "ok": False,
            "model": model,
            "message": "LLM connection test failed: model returned an empty response",
        }

    return {
        "ok": True,
        "model": model,
        "message": "LLM connection test passed.",
    }
