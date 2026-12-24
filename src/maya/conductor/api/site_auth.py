"""
Shared site access gate for public Alpha hosting.

When ``MAYA_SITE_ACCESS_CODE`` is set, all ``/api/*`` routes except health and
auth endpoints require a signed HttpOnly session cookie. Local development
leaves the env unset so auth stays off.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

COOKIE_NAME = "maya_site_auth"
DEFAULT_TTL_SEC = 7 * 24 * 60 * 60


def site_auth_required() -> bool:
    """True when a site access code is configured."""

    return bool(get_site_access_code())


def get_site_access_code() -> str:
    return (os.environ.get("MAYA_SITE_ACCESS_CODE") or "").strip()


def get_site_auth_ttl_sec() -> int:
    raw = (os.environ.get("MAYA_SITE_AUTH_TTL_SEC") or "").strip()
    if not raw:
        return DEFAULT_TTL_SEC
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_TTL_SEC
    return max(300, value)


# Used when no secret is configured (local mode only; public mode refuses to start).
# Never derived from the access code: anyone holding a cookie could then guess weak
# codes offline. Sessions simply end when the process restarts.
_PROCESS_SECRET = secrets.token_urlsafe(48)


def _signing_secret() -> bytes:
    secret = (os.environ.get("MAYA_SITE_AUTH_SECRET") or "").strip() or _PROCESS_SECRET
    # The code is mixed in so that changing it signs everyone out.
    material = f"maya-site-auth-v2:{get_site_access_code()}".encode()
    return hmac.new(secret.encode("utf-8"), material, hashlib.sha256).digest()


def verify_access_code(candidate: str) -> bool:
    expected = get_site_access_code()
    if not expected:
        return True
    return hmac.compare_digest(
        (candidate or "").strip().encode("utf-8"),
        expected.encode("utf-8"),
    )


def create_session_token(*, ttl_sec: int | None = None) -> str:
    ttl = ttl_sec if ttl_sec is not None else get_site_auth_ttl_sec()
    exp = int(time.time()) + max(300, ttl)
    nonce = secrets.token_urlsafe(16)
    body = f"{exp}.{nonce}"
    sig = hmac.new(_signing_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def validate_session_token(token: str | None) -> bool:
    if not token or token.count(".") != 2:
        return False
    exp_s, nonce, sig = token.split(".", 2)
    if not exp_s.isdigit() or not nonce or not sig:
        return False
    body = f"{exp_s}.{nonce}"
    expected = hmac.new(_signing_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    return int(exp_s) >= int(time.time())


def request_authenticated(request: Request) -> bool:
    if not site_auth_required():
        return True
    return validate_session_token(request.cookies.get(COOKIE_NAME))


def auth_status(request: Request) -> dict[str, Any]:
    required = site_auth_required()
    return {
        "required": required,
        "authenticated": (not required) or request_authenticated(request),
    }


def _cookie_secure(request: Request) -> bool:
    forwarded = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    if forwarded:
        return forwarded.lower() == "https"
    return request.url.scheme == "https"


def set_auth_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=_cookie_secure(request),
        samesite="lax",
        max_age=get_site_auth_ttl_sec(),
        path="/",
    )


def clear_auth_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        secure=_cookie_secure(request),
        httponly=True,
        samesite="lax",
    )


def is_public_api_path(path: str) -> bool:
    if path == "/api/health":
        return True
    if path.startswith("/api/auth/"):
        return True
    return False


async def site_auth_middleware(request: Request, call_next):
    if not site_auth_required():
        return await call_next(request)

    path = request.url.path
    if not path.startswith("/api/") or is_public_api_path(path):
        return await call_next(request)

    if request_authenticated(request):
        return await call_next(request)

    return JSONResponse({"detail": "Authentication required"}, status_code=401)
