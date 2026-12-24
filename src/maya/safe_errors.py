"""
Errors that may be shown to a browser.

Exception text from libraries can hold API keys, request URLs, server paths or
upstream response bodies. Only ``PublicError`` messages, which are written by
MAYA for the user, are passed through; everything else is mapped to a fixed
message and logged server-side in redacted form.
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path

from maya_papers_mcp.safe_http import redact_text

logger = logging.getLogger("maya.errors")

GENERIC_MESSAGE = "Something went wrong on the server. Please try again."


class PublicError(ValueError):
    """A problem described in words written for the user."""

    status_code = 400


class SessionNotFoundError(PublicError):
    status_code = 404

    def __init__(self) -> None:
        super().__init__("Session not found. It may have expired — start a new run.")


class ConflictError(PublicError):
    status_code = 409


class CapacityError(PublicError):
    status_code = 429


def _chain(exc: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in seen and len(seen) < 8:
        seen.append(current)
        if isinstance(current, BaseExceptionGroup) and current.exceptions:
            current = current.exceptions[0]
        else:
            current = current.__cause__ or current.__context__
    return seen


def _llm_status_message(exc: BaseException) -> str | None:
    """Fixed wording for OpenAI-compatible client errors (matched by module)."""

    if not type(exc).__module__.startswith("openai"):
        return None
    name = type(exc).__name__
    if name == "APITimeoutError":
        return "The language model did not respond in time."
    if name == "APIConnectionError":
        return "Could not connect to the language model API. Check the base URL."
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        return "The language model API rejected the API key (or it lacks access to this model)."
    if status == 404:
        return "The language model API did not recognise this model or base URL."
    if status == 429:
        return "The language model API reported a rate limit or an exhausted quota."
    if status == 400:
        return "The language model API rejected the request (check the model name)."
    if isinstance(status, int) and status >= 500:
        return "The language model API had an internal error. Try again later."
    return "The language model request failed."


_BAD_REPLY_HINTS = ("invalid json", "no json object", "json must be", "empty content")


def public_message(exc: BaseException, *, fallback: str = GENERIC_MESSAGE) -> str:
    """Map any exception to text that is safe to return to a client."""

    chain = _chain(exc)
    for item in chain:
        if isinstance(item, PublicError):
            return redact_text(item)
        llm = _llm_status_message(item)
        if llm:
            return llm
        if type(item).__name__ == "McpNotConfiguredError":
            return "Literature search is not configured on this server."
    for item in chain:
        text = str(item).lower()
        if isinstance(item, ValueError) and any(hint in text for hint in _BAD_REPLY_HINTS):
            return "The language model returned a reply that could not be used. Try another model."
        if isinstance(item, TimeoutError) or "timed out" in text or "timeout" in text:
            return "A request to an external service timed out. Please try again."
    return fallback


def log_exception(event: str, exc: BaseException) -> None:
    """Log type, redacted text and code location; never a raw traceback."""

    frames = traceback.extract_tb(exc.__traceback__)[-4:]
    where = " < ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(frames))
    detail = " <- ".join(
        f"{type(item).__name__}: {redact_text(item)[:300]}" for item in _chain(exc)
    )
    logger.warning("%s: %s [%s]", event, detail, where or "no traceback")


def report(event: str, exc: BaseException, *, fallback: str = GENERIC_MESSAGE) -> str:
    """Log ``exc`` and return the message to show."""

    log_exception(event, exc)
    return public_message(exc, fallback=fallback)
