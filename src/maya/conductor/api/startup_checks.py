"""
Refuse to start in a configuration that would expose MAYA by accident.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import sys

from maya import config
from maya.conductor.api.site_auth import get_site_access_code

logger = logging.getLogger("maya.startup")

MIN_SECRET_CHARS = 32
OPEN_ACCESS_ENV = "MAYA_ALLOW_INSECURE_OPEN_ACCESS"

# In public mode visitors bring their own keys. Removing the server's from the
# environment means no fallback in a dependency can ever use them.
_SERVER_SECRET_ENV = (
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "OPENAI_ORG_ID",
    "OPENAI_ORGANIZATION",
    "OPENAI_PROJECT_ID",
    "UNPAYWALL_EMAIL",
    "SEMANTIC_SCHOLAR_API_KEY",
    "SEMANTIC_SCHOLAR_API_URL",
    "OPENALEX_API_KEY",
    "OPENALEX_API_URL",
    "OPENALEX_MAILTO",
    "ARXIV_API_URL",
)


class UnsafeStartupError(RuntimeError):
    """The server configuration is not safe to run."""


def open_access_allowed() -> bool:
    """True when the operator explicitly accepts running without an access code."""

    raw = (os.environ.get(OPEN_ACCESS_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def detect_bind_host(argv: list[str] | None = None) -> str:
    """
    Address the server was asked to listen on, from the command line.

    ASGI apps are not told this at startup. Covers uvicorn (``--host``,
    ``UVICORN_HOST``) and gunicorn (``-b`` / ``--bind``); uvicorn's own default is
    127.0.0.1. A server started from Python code is not detected.
    """

    args = sys.argv[1:] if argv is None else argv
    host = os.environ.get("UVICORN_HOST") or "127.0.0.1"
    for index, arg in enumerate(args):
        name, has_value, value = arg.partition("=")
        if name not in {"--host", "--bind", "-b"}:
            continue
        if not has_value:
            value = args[index + 1] if index + 1 < len(args) else ""
        host = value if name == "--host" else value.rpartition(":")[0]
    return host.strip().strip("[]")


def is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_startup_config(argv: list[str] | None = None) -> None:
    """Raise ``UnsafeStartupError`` when the instance would be open to strangers."""

    code = get_site_access_code()
    public = config.client_credentials_only()

    if not code and not open_access_allowed():
        if public:
            raise UnsafeStartupError(
                "Public mode (MAYA_MEMORY_ENABLED=0) requires MAYA_SITE_ACCESS_CODE. "
                f"For an open demo without a code, set {OPEN_ACCESS_ENV}=1."
            )
        if not is_loopback_host(detect_bind_host(argv)):
            raise UnsafeStartupError(
                "Refusing to listen on a network address without MAYA_SITE_ACCESS_CODE: "
                "anyone who can reach this port could use your saved API keys. Set a code, "
                f"bind to 127.0.0.1, or set {OPEN_ACCESS_ENV}=1 to accept the risk."
            )
    if not code:
        if public or not is_loopback_host(detect_bind_host(argv)):
            logger.warning("starting WITHOUT an access code (%s is set)", OPEN_ACCESS_ENV)
        return

    if public:
        secret = (os.environ.get("MAYA_SITE_AUTH_SECRET") or "").strip()
        if len(secret) < MIN_SECRET_CHARS or secret == code:
            raise UnsafeStartupError(
                "Public mode requires MAYA_SITE_AUTH_SECRET: a random value of at least "
                f"{MIN_SECRET_CHARS} characters that differs from the access code. Create one "
                'with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )


def scrub_server_secrets() -> None:
    """
    Public mode: drop provider and LLM credentials from the environment.

    Also the proxy option: a proxy resolves names itself, which would weaken the
    check that keeps visitors' links away from internal addresses.
    """

    if os.environ.pop("MAYA_PAPERS_USE_PROXY", None):
        logger.warning("MAYA_PAPERS_USE_PROXY is ignored in public mode")
    for name in _SERVER_SECRET_ENV:
        os.environ.pop(name, None)
    os.environ["MAYA_PAPERS_NO_DOTENV"] = "1"


def require_private_dev_server() -> None:
    """Guard for the single-team servers, which have no login or session ownership."""

    if config.client_credentials_only() or not is_loopback_host(detect_bind_host()):
        raise UnsafeStartupError(
            "This single-team server is for local development only: bind it to 127.0.0.1 in "
            "local mode, or run maya.conductor.api.server instead."
        )
