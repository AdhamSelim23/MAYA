"""
Format MCP / asyncio errors for diagnostics (including ExceptionGroup on Windows).
"""

from __future__ import annotations

from maya_papers_mcp.safe_http import redact_text


def flatten_exception(exc: BaseException) -> str:
    """Readable single-string error without keys, query strings or file paths."""

    return redact_text(_flatten(exc))


def _flatten(exc: BaseException, *, _depth: int = 0) -> str:
    """
    Turn ExceptionGroup / TaskGroup wrappers into a readable single string.
    """

    if _depth > 6:
        return str(exc)

    if isinstance(exc, BaseExceptionGroup):
        parts = [_flatten(sub, _depth=_depth + 1) for sub in exc.exceptions]
        return " | ".join(parts)

    msg = str(exc).strip()
    if isinstance(exc, RuntimeError) and exc.__cause__ and exc.__cause__ is not exc:
        sub = _flatten(exc.__cause__, _depth=_depth + 1)
        if sub and sub not in msg:
            return f"{msg} — {sub}"
        return msg

    if exc.__cause__ and exc.__cause__ is not exc:
        sub = _flatten(exc.__cause__, _depth=_depth + 1)
        if sub and sub not in msg:
            return f"{type(exc).__name__}: {msg} — {sub}"
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__
