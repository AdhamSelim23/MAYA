"""
ASGI guards that run before any endpoint: allowed hosts, request size, and the
debug surface that must not exist on a public site.
"""

from __future__ import annotations

import ipaddress
import os
import re

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from maya import config

_LOCAL_HOSTS = ("localhost", "*.localhost")
_UPLOAD_PATH = re.compile(r"^/api/conductor/[^/]+/uploads/?$")
_DEFAULT_BODY_LIMIT = 2 * 1024 * 1024
_UPLOAD_FORM_OVERHEAD = 1024 * 1024
_DEBUG_PATHS = frozenset(
    {
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/openapi.json",
        "/api/conductor/mcp-probe",
    }
)


def allowed_hosts() -> tuple[str, ...]:
    """
    Host names this server answers to (``MAYA_ALLOWED_HOSTS``, comma-separated).

    Default: any host in public mode (it is meant to be reached by its domain),
    and only this computer's names in local mode.
    """

    raw = os.environ.get("MAYA_ALLOWED_HOSTS") or ""
    hosts = tuple(h.strip().lower() for h in raw.split(",") if h.strip())
    if hosts:
        return hosts if config.client_credentials_only() else (*_LOCAL_HOSTS, *hosts)
    return ("*",) if config.client_credentials_only() else _LOCAL_HOSTS


def _host_name(header: str) -> str:
    value = header.strip().lower()
    if value.startswith("["):
        return value[1:].partition("]")[0]
    return value.partition(":")[0].rstrip(".")


def is_allowed_host(header: str) -> bool:
    patterns = allowed_hosts()
    if "*" in patterns:
        return True
    host = _host_name(header)
    if not config.client_credentials_only():
        # DNS rebinding needs a domain name the attacker controls. An address typed
        # directly, such as a LAN IP the user chose to bind to, is not an attack.
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            pass
    return any(
        host == pattern or (pattern.startswith("*.") and host.endswith(pattern[1:]))
        for pattern in patterns
    )


class AllowedHostMiddleware:
    """
    ``TrustedHostMiddleware`` with settings read per request and IP support.

    Without it, a web page could point its own domain at 127.0.0.1 and talk to a
    local MAYA as if it were same-origin (DNS rebinding).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            header = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
            if not is_allowed_host(header):
                response = PlainTextResponse("Invalid host header", status_code=400)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _body_limit(path: str) -> int:
    if _UPLOAD_PATH.match(path):
        from maya.teams.results.user_uploads import get_max_upload_pdf_bytes

        return get_max_upload_pdf_bytes() + _UPLOAD_FORM_OVERHEAD
    return _DEFAULT_BODY_LIMIT


class BodyLimitMiddleware:
    """Reject oversized bodies while they stream in, before they are buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = _body_limit(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": "Request is too large"}, status_code=413)
            await response(scope, receive, send)
            return

        received = 0

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body") or b"")
                if received > limit:
                    raise HTTPException(status_code=413, detail="Request is too large")
            return message

        await self.app(scope, counted_receive, send)


async def public_surface_middleware(request: Request, call_next):
    """Hide debug endpoints in public mode, and memory lookups when memory is off."""

    path = request.url.path.rstrip("/")
    hidden = (path in _DEBUG_PATHS and config.client_credentials_only()) or (
        path.startswith("/api/conductor/memory/") and not config.is_memory_enabled()
    )
    if hidden:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)
