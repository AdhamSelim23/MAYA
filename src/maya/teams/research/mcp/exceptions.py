"""
Format MCP / asyncio errors for diagnostics (including ExceptionGroup on Windows).
"""

from __future__ import annotations


def flatten_exception(exc: BaseException, *, _depth: int = 0) -> str:
    """
    Turn ExceptionGroup / TaskGroup wrappers into a readable single string.
    """

    if _depth > 6:
        return str(exc)

    if isinstance(exc, BaseExceptionGroup):
        parts = [flatten_exception(sub, _depth=_depth + 1) for sub in exc.exceptions]
        return " | ".join(parts)

    msg = str(exc).strip()
    if isinstance(exc, RuntimeError) and exc.__cause__ and exc.__cause__ is not exc:
        sub = flatten_exception(exc.__cause__, _depth=_depth + 1)
        if sub and sub not in msg:
            return f"{msg} — {sub}"
        return msg

    if exc.__cause__ and exc.__cause__ is not exc:
        sub = flatten_exception(exc.__cause__, _depth=_depth + 1)
        if sub and sub not in msg:
            return f"{type(exc).__name__}: {msg} — {sub}"
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__
