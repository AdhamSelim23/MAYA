"""
Simple in-process per-IP rate limits for public hosting.

Designed for a single uvicorn worker (``WEB_CONCURRENCY=1``). Prefer platform
or reverse-proxy limits in front as well; this is a backstop against abuse of
expensive endpoints (start/login/settings probes).
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse


def rate_limit_enabled() -> bool:
    raw = (os.environ.get("MAYA_RATE_LIMIT_ENABLED") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    if raw in {"1", "true", "yes", "on"}:
        return True
    # Public/alpha mode defaults to on; local open mode stays off unless set.
    try:
        from maya import config

        return config.client_credentials_only()
    except Exception:
        return False


def _positive_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def start_limit_per_hour() -> int:
    return _positive_int("MAYA_RL_START_PER_HOUR", 8)


def login_limit_per_hour() -> int:
    return _positive_int("MAYA_RL_LOGIN_PER_HOUR", 30)


def api_limit_per_minute() -> int:
    return _positive_int("MAYA_RL_API_PER_MINUTE", 180)


def client_ip(request: Request) -> str:
    """Best-effort client IP (honors first X-Forwarded-For hop on Render/etc.)."""

    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _WindowCounter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, *, limit: int, window_sec: float) -> tuple[bool, int, int]:
        """
        Record one hit.

        Returns ``(allowed, remaining, retry_after_sec)``.
        """

        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            q = self._events[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_sec - (now - q[0])) + 1)
                return False, 0, retry
            q.append(now)
            remaining = max(0, limit - len(q))
            return True, remaining, 0


_COUNTER = _WindowCounter()


def _bucket_for(request: Request) -> str | None:
    """Return rate-limit bucket key, or None if this path is not limited."""

    path = request.url.path
    method = request.method.upper()

    if path == "/api/health":
        return None
    if not path.startswith("/api/"):
        return None

    ip = client_ip(request)
    if method == "POST" and path == "/api/auth/login":
        return f"login:{ip}"
    if method == "POST" and path == "/api/conductor/start":
        return f"start:{ip}"
    if method == "PUT" and path in {
        "/api/conductor/llm-settings",
        "/api/conductor/mcp-settings",
    }:
        return f"probe:{ip}"
    if method == "POST" and path == "/api/conductor/mcp-probe":
        return f"probe:{ip}"
    # General API traffic (status polling, resume, settings GET, etc.)
    return f"api:{ip}"


def _limit_for_bucket(bucket: str) -> tuple[int, float]:
    if bucket.startswith("login:"):
        return login_limit_per_hour(), 3600.0
    if bucket.startswith("start:"):
        return start_limit_per_hour(), 3600.0
    if bucket.startswith("probe:"):
        return _positive_int("MAYA_RL_PROBE_PER_HOUR", 40), 3600.0
    return api_limit_per_minute(), 60.0


async def rate_limit_middleware(request: Request, call_next: Callable):
    if not rate_limit_enabled():
        return await call_next(request)

    bucket = _bucket_for(request)
    if bucket is None:
        return await call_next(request)

    limit, window = _limit_for_bucket(bucket)
    allowed, remaining, retry_after = _COUNTER.hit(bucket, limit=limit, window_sec=window)
    if not allowed:
        return JSONResponse(
            {
                "detail": (
                    "Rate limit exceeded. Slow down and retry shortly "
                    f"(retry in about {retry_after}s)."
                )
            },
            status_code=429,
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response
