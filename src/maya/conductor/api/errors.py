"""
Turn exceptions into HTTP responses that are safe to show.
"""

from __future__ import annotations

from fastapi import HTTPException
from starlette.exceptions import HTTPException as StarletteHTTPException

from maya.safe_errors import GENERIC_MESSAGE, PublicError, public_message, report


def http_error(
    exc: Exception,
    *,
    status_code: int = 500,
    fallback: str = GENERIC_MESSAGE,
) -> HTTPException:
    """``status_code`` applies only to errors that are not the caller's fault."""

    if isinstance(exc, StarletteHTTPException):
        return HTTPException(exc.status_code, detail=exc.detail, headers=exc.headers)
    if isinstance(exc, PermissionError) and type(exc) is SessionOwnerError:
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, PublicError):
        return HTTPException(status_code=exc.status_code, detail=public_message(exc))
    return HTTPException(
        status_code=status_code, detail=report("request failed", exc, fallback=fallback)
    )


class SessionOwnerError(PermissionError):
    """The caller does not hold this session's owner token."""

    def __init__(self) -> None:
        super().__init__(
            "This research session belongs to another browser tab. Start a new run from this device."
        )
