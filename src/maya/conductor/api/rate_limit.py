"""
Simple in-process per-IP rate limits for public hosting.

Designed for a single uvicorn worker (``WEB_CONCURRENCY=1``). Prefer platform
or reverse-proxy limits in front as well; this is a backstop against abuse of
expensive endpoints (start/login/settings probes).
"""

from __future__ import annotations

import ipaddress
import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse

_PRUNE_INTERVAL_SEC = 300.0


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


def login_failure_limit_per_hour() -> int:
    """Failed logins from all addresses together before login pauses."""

    return _positive_int("MAYA_RL_LOGIN_FAILURES_PER_HOUR", 100)


def trusted_proxy_hops() -> int:
    """
    Number of proxies in front of MAYA that append to ``X-Forwarded-For``.

    0 (default) ignores the header, which any client can write.
    """

    raw = (os.environ.get("MAYA_TRUSTED_PROXY_HOPS") or "").strip()
    return min(int(raw), 20) if raw.isdigit() else 0


def _address_key(value: str) -> str | None:
    """Canonical address; IPv6 is grouped by /64, which one user controls."""

    try:
        ip = ipaddress.ip_address(value.strip().split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def client_ip(request: Request) -> str:
    """
    Address used for rate limits and access logs.

    Each trusted proxy appends the address it saw, so with N trusted proxies the
    Nth entry from the right was written by our own infrastructure. Everything to
    its left came from the client and is ignored.
    """

    hops = trusted_proxy_hops()
    if hops:
        entries = ",".join(request.headers.getlist("x-forwarded-for")).split(",")
        if len(entries) >= hops:
            address = _address_key(entries[-hops])
            if address:
                return address
    peer = request.client.host if request.client else ""
    return _address_key(peer) or peer or "unknown"


class _WindowCounter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._windows: dict[str, float] = {}
        self._next_prune = 0.0

    def _prune(self, now: float) -> None:
        """Drop buckets with no hit inside their window (caller holds the lock)."""

        if now < self._next_prune:
            return
        self._next_prune = now + _PRUNE_INTERVAL_SEC
        for key in list(self._events):
            events = self._events[key]
            if not events or events[-1] < now - self._windows.get(key, 0.0):
                self._events.pop(key, None)
                self._windows.pop(key, None)

    def blocked(self, key: str, *, limit: int, window_sec: float) -> int:
        """Seconds until ``key`` may be used again, or 0; records nothing."""

        now = time.monotonic()
        with self._lock:
            q = self._events.get(key)
            recent = [t for t in q or () if t >= now - window_sec]
            if len(recent) < limit:
                return 0
            return max(1, int(window_sec - (now - recent[0])) + 1)

    def hit(self, key: str, *, limit: int, window_sec: float) -> tuple[bool, int, int]:
        """
        Record one hit.

        Returns ``(allowed, remaining, retry_after_sec)``.
        """

        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            self._prune(now)
            q = self._events[key]
            self._windows[key] = window_sec
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_sec - (now - q[0])) + 1)
                return False, 0, retry
            q.append(now)
            remaining = max(0, limit - len(q))
            return True, remaining, 0


_COUNTER = _WindowCounter()
_LOGIN_FAILURES = "login-failures"


def login_retry_after_sec() -> int:
    """
    Seconds login is paused for everyone after too many wrong codes, else 0.

    Per-IP limits do not stop guessing from many addresses. Visitors who are
    already signed in are not affected.
    """

    return _COUNTER.blocked(
        _LOGIN_FAILURES, limit=login_failure_limit_per_hour(), window_sec=3600.0
    )


def record_login_failure() -> None:
    _COUNTER.hit(_LOGIN_FAILURES, limit=login_failure_limit_per_hour(), window_sec=3600.0)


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
    if method == "POST" and path.endswith("/uploads"):
        return f"upload:{ip}"
    # General API traffic (status polling, resume, settings GET, etc.)
    return f"api:{ip}"


def _limit_for_bucket(bucket: str) -> tuple[int, float]:
    if bucket.startswith("login:"):
        return login_limit_per_hour(), 3600.0
    if bucket.startswith("start:"):
        return start_limit_per_hour(), 3600.0
    if bucket.startswith("upload:"):
        return _positive_int("MAYA_RL_UPLOAD_PER_HOUR", 60), 3600.0
    if bucket.startswith("probe:"):
        return _positive_int("MAYA_RL_PROBE_PER_HOUR", 40), 3600.0
    return api_limit_per_minute(), 60.0


def _bucket_active(bucket: str) -> bool:
    if rate_limit_enabled():
        return True
    # Guessing the access code is limited wherever a code is set, unless limits were
    # switched off explicitly.
    return (
        bucket.startswith("login:")
        and bool((os.environ.get("MAYA_SITE_ACCESS_CODE") or "").strip())
        and not (os.environ.get("MAYA_RATE_LIMIT_ENABLED") or "").strip()
    )


async def rate_limit_middleware(request: Request, call_next: Callable):
    bucket = _bucket_for(request)
    if bucket is None or not _bucket_active(bucket):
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
