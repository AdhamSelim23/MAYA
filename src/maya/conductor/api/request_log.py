"""
Lightweight request logging for ops (no bodies, cookies, or secrets).

Emits one JSON line per ``/api/*`` response so Render/Fly logs show method,
path, status, duration, and client IP without SSH archaeology.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse

from maya.conductor.api.rate_limit import client_ip
from maya.safe_errors import report

logger = logging.getLogger("maya.access")


def configure_maya_logging() -> None:
    """Ensure maya loggers emit to stderr (picked up by container platforms)."""

    # httpx logs full request URLs at INFO, including API keys in query strings.
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    root = logging.getLogger("maya")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root.propagate = False


async def request_log_middleware(request: Request, call_next: Callable):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    started = time.perf_counter()
    status = 500
    errored = False
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    except Exception as exc:
        # Handled here so the server never prints a raw traceback, which could
        # contain a visitor's key.
        errored = True
        return JSONResponse({"detail": report("unhandled error", exc)}, status_code=500)
    finally:
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "method": request.method,
                    "path": path,
                    "status": status,
                    "duration_ms": int((time.perf_counter() - started) * 1000),
                    "client_ip": client_ip(request),
                    "error": errored,
                },
                separators=(",", ":"),
            )
        )
