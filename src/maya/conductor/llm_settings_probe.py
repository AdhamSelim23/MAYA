"""
Test LLM settings with a live chat request before persisting them.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langchain_core.messages import HumanMessage

from maya.conductor.llm_settings import apply_llm_settings_to_env

_LLM_ENV_KEYS = (
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "OPENAI_API_KEY",
)

_PROBE_MESSAGE = "Reply with the single word OK."


@contextmanager
def temporary_llm_settings_env(settings: dict[str, Any]) -> Iterator[None]:
    """Apply LLM settings to env for a probe, then restore."""

    backup = {key: os.environ.get(key) for key in _LLM_ENV_KEYS}
    try:
        apply_llm_settings_to_env(settings)
        yield
    finally:
        for key, value in backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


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


def _make_probe_chat_model():
    """Build a chat model with a short timeout and no retries for connection tests."""

    from langchain_openai import ChatOpenAI

    from maya.config import build_chat_openai_kwargs

    kwargs = build_chat_openai_kwargs()
    # A connection test must fail fast: bound the wait and skip retry backoff so a
    # wrong base URL / key returns an error instead of hanging for minutes.
    kwargs["timeout"] = _probe_timeout_sec()
    kwargs["max_retries"] = 0
    return ChatOpenAI(**kwargs)


def probe_llm_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """
    Send one minimal chat message using the given settings.

    Returns ``{ok, model, message, response_preview}``.
    """

    model = str(settings.get("model") or "").strip()
    try:
        with temporary_llm_settings_env(settings):
            llm = _make_probe_chat_model()
            reply = llm.invoke([HumanMessage(content=_PROBE_MESSAGE)])
    except Exception as exc:
        return {
            "ok": False,
            "model": model,
            "response_preview": "",
            "message": f"LLM connection test failed: {exc}",
        }

    text = _response_text(getattr(reply, "content", reply))
    if not text:
        return {
            "ok": False,
            "model": model,
            "response_preview": "",
            "message": "LLM connection test failed: model returned an empty response",
        }

    preview = text[:120]
    return {
        "ok": True,
        "model": model,
        "response_preview": preview,
        "message": f"LLM connection test passed (response: {preview!r}).",
    }
