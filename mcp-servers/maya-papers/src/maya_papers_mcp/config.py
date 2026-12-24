"""
Environment configuration for maya-papers MCP server.
"""

from __future__ import annotations

import os
from pathlib import Path

from maya_papers_mcp.runtime_env import getenv


def _load_dotenv() -> None:
    # Public hosting: the parent passes an explicit environment, and server secrets
    # in a ``.env`` file must not be picked up on a visitor's behalf.
    if os.environ.get("MAYA_PAPERS_NO_DOTENV") == "1":
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    candidates = [
        Path(__file__).resolve().parents[2],  # maya-papers/
        Path(__file__).resolve().parents[3],  # mcp-servers/
        Path(__file__).resolve().parents[4],  # Maya repo root
    ]
    for base in candidates:
        env_file = base / ".env"
        if env_file.is_file():
            load_dotenv(env_file, override=False)


_load_dotenv()


def get_unpaywall_email() -> str:
    email = (getenv("UNPAYWALL_EMAIL") or "").strip()
    if not email:
        raise ValueError(
            "UNPAYWALL_EMAIL is required for Unpaywall API "
            "(set in environment or mcp-servers/maya-papers/.env)"
        )
    return email


def get_arxiv_min_interval_sec() -> float:
    """Minimum seconds between arXiv HTTP requests (global lock; default 6s)."""

    raw = getenv("ARXIV_MIN_INTERVAL_SEC", "6.0").strip()
    try:
        return max(3.0, float(raw))
    except ValueError:
        return 6.0


def get_http_timeout_sec() -> float:
    raw = getenv("HTTP_TIMEOUT_SEC", "60").strip()
    try:
        return max(5.0, float(raw))
    except ValueError:
        return 60.0


def get_arxiv_max_fetch_sec() -> float:
    """Wall-clock cap per arXiv request (retries + rate-limit sleeps)."""

    raw = getenv("ARXIV_MAX_FETCH_SEC", "90").strip()
    try:
        return max(10.0, min(180.0, float(raw)))
    except ValueError:
        return 55.0


def get_arxiv_max_retries() -> int:
    raw = getenv("ARXIV_MAX_RETRIES", "5").strip()
    try:
        return max(1, min(5, int(raw)))
    except ValueError:
        return 3


def get_arxiv_429_cooldown_sec() -> float:
    """Extra global cooldown after arXiv returns HTTP 429."""

    raw = getenv("ARXIV_429_COOLDOWN_SEC", "30").strip()
    try:
        return max(10.0, float(raw))
    except ValueError:
        return 20.0


def get_fulltext_body_max_chars() -> int | None:
    """
    Max characters kept from a PDF body when building sections.

    ``0`` or unset unlimited env → ``None`` (no body truncation).
    """

    raw = getenv("MAYA_FULLTEXT_BODY_MAX_CHARS", "120000").strip()
    if raw == "0":
        return None
    try:
        return max(10_000, int(raw))
    except ValueError:
        return 120_000


def get_pdf_max_bytes() -> int:
    raw = getenv("PDF_MAX_MB", "25").strip()
    try:
        mb = max(1, int(raw))
    except ValueError:
        mb = 25
    return mb * 1024 * 1024


def get_user_agent() -> str:
    default = "MayaPapersMCP/0.1 (academic research)"
    return (getenv("ARXIV_USER_AGENT") or default).strip() or default


def get_arxiv_api_url() -> str:
    raw = (getenv("ARXIV_API_URL") or "").strip()
    if raw:
        return raw.rstrip("/")
    return "https://export.arxiv.org/api/query"


def get_semantic_scholar_api_url() -> str:
    raw = (getenv("SEMANTIC_SCHOLAR_API_URL") or "").strip()
    if raw:
        return raw.rstrip("/")
    return "https://api.semanticscholar.org/graph/v1"


def get_semantic_scholar_api_key() -> str:
    env = (getenv("SEMANTIC_SCHOLAR_API_KEY") or "").strip()
    if env:
        return env
    try:
        from maya_papers_mcp.settings import provider_config

        return str(provider_config("semantic_scholar").get("api_key") or "").strip()
    except ImportError:
        return ""


def semantic_scholar_api_key_configured() -> bool:
    return bool(get_semantic_scholar_api_key())


def get_semantic_scholar_min_interval_sec() -> float:
    """
    Minimum seconds between Semantic Scholar HTTP requests (global lock).

    With an API key the default is **1.0s** (1 request/second tier). Without a key, 3.0s.
    Override with ``SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC``.
    """

    raw = getenv("SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC", "").strip()
    if raw:
        try:
            return max(1.0, float(raw))
        except ValueError:
            pass
    if semantic_scholar_api_key_configured():
        return 1.0
    return 3.0


def get_semantic_scholar_429_cooldown_sec() -> float:
    default = "10" if semantic_scholar_api_key_configured() else "20"
    raw = getenv("SEMANTIC_SCHOLAR_429_COOLDOWN_SEC", default).strip()
    try:
        return max(5.0, float(raw))
    except ValueError:
        return 10.0 if semantic_scholar_api_key_configured() else 20.0


def get_semantic_scholar_max_retries() -> int:
    raw = getenv("SEMANTIC_SCHOLAR_MAX_RETRIES", "5").strip()
    try:
        return max(2, min(8, int(raw)))
    except ValueError:
        return 5


def get_openalex_api_url() -> str:
    raw = (getenv("OPENALEX_API_URL") or "").strip()
    if raw:
        return raw.rstrip("/")
    return "https://api.openalex.org"


def get_openalex_mailto() -> str:
    env = (getenv("OPENALEX_MAILTO") or "").strip()
    if env:
        return env
    try:
        from maya_papers_mcp.settings import provider_config

        return str(provider_config("openalex").get("mailto") or "").strip()
    except ImportError:
        return ""


def _sanitize_openalex_api_key(key: str) -> str:
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) < 8 or any(ch.isspace() for ch in cleaned):
        return ""
    lowered = cleaned.lower()
    bad_markers = (
        "curl",
        "http://",
        "https://",
        "your_key",
        "api_key=",
        "api.openalex.org",
        '"',
        "'",
    )
    if any(marker in lowered for marker in bad_markers):
        return ""
    return cleaned


def get_openalex_api_key() -> str:
    env = _sanitize_openalex_api_key(getenv("OPENALEX_API_KEY") or "")
    if env:
        return env
    try:
        from maya_papers_mcp.settings import provider_config

        return _sanitize_openalex_api_key(str(provider_config("openalex").get("api_key") or ""))
    except ImportError:
        return ""
