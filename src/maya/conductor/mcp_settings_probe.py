"""
Test MCP database settings with a live search before persisting them.
"""

from __future__ import annotations

import importlib.util
from typing import Any

from maya_papers_mcp.safe_http import describe_error

from maya.conductor.credential_context import papers_settings_overlay
from maya.conductor.mcp_providers import provider_by_id
from maya.conductor.mcp_settings import active_source_from_settings
from maya.safe_errors import log_exception

_PROBE_QUERY = "machine learning"
_PROBE_LIMIT = 1

# A connection test must stay snappy. Without this, an arXiv probe can sleep and
# retry for up to ARXIV_MAX_FETCH_SEC (90s), which previously froze the API while
# the UI hung on "Testing connection…". The Semantic Scholar overrides keep the
# probe from sleeping through several escalating 429 cooldowns (20s→80s) before
# failing — a single fast attempt is enough to confirm the endpoint is reachable.
_PROBE_ENV_OVERRIDES = {
    "HTTP_TIMEOUT_SEC": "10",
    "ARXIV_MAX_FETCH_SEC": "12",
    "ARXIV_MAX_RETRIES": "2",
    "ARXIV_429_COOLDOWN_SEC": "10",
    "SEMANTIC_SCHOLAR_MAX_RETRIES": "2",
    "SEMANTIC_SCHOLAR_429_COOLDOWN_SEC": "5",
    "SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC": "1",
}

# Hitting a provider's public rate limit during a connection test still proves the
# endpoint is reachable and correctly configured, so we let the user select the
# database with a warning rather than blocking them outright. This matters most for
# Semantic Scholar, whose keyless shared pool returns 429 very frequently.
_RATE_LIMIT_TOKENS = ("429", "too many requests", "rate limit")


def _is_rate_limit_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(token in text for token in _RATE_LIMIT_TOKENS)


def _maya_papers_installed() -> bool:
    return importlib.util.find_spec("maya_papers_mcp") is not None


def _run_probe_search(provider_id: str) -> list[dict[str, Any]]:
    if provider_id == "arxiv":
        from maya_papers_mcp.arxiv_client import search_arxiv

        return search_arxiv(_PROBE_QUERY, _PROBE_LIMIT)
    if provider_id == "semantic_scholar":
        from maya_papers_mcp.semantic_scholar_client import search_semantic_scholar

        return search_semantic_scholar(_PROBE_QUERY, _PROBE_LIMIT)
    if provider_id == "openalex":
        from maya_papers_mcp.openalex_client import search_openalex

        return search_openalex(_PROBE_QUERY, _PROBE_LIMIT)
    raise ValueError(f"unsupported MCP provider: {provider_id}")


def probe_mcp_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """
    Run one minimal search against the selected provider.

    Returns ``{ok, provider, message, papers_found}``.
    """

    provider_id = active_source_from_settings(settings)
    spec = provider_by_id(provider_id)
    label = spec["label"] if spec else provider_id

    if not _maya_papers_installed():
        return {
            "ok": False,
            "provider": provider_id,
            "papers_found": 0,
            "message": (
                "maya-papers MCP is not installed (run: pip install -e ./mcp-servers/maya-papers)"
            ),
        }

    try:
        with papers_settings_overlay(settings, _PROBE_ENV_OVERRIDES):
            results = _run_probe_search(provider_id)
    except Exception as exc:
        if _is_rate_limit_error(exc):
            return {
                "ok": True,
                "provider": provider_id,
                "papers_found": 0,
                "rate_limited": True,
                "message": (
                    f"{label} is reachable but rate-limited right now. "
                    "You can use it; add an API key for higher limits, "
                    "or expect slower searches."
                ),
            }
        log_exception("database probe failed", exc)
        return {
            "ok": False,
            "provider": provider_id,
            "papers_found": 0,
            "message": f"{label} connection test failed: {describe_error(exc)}",
        }

    count = len(results)
    if count:
        detail = f"received {count} test result(s)"
    else:
        detail = "API responded but returned no papers for the test query"

    return {
        "ok": True,
        "provider": provider_id,
        "papers_found": count,
        "message": f"{label} connection test passed ({detail}).",
    }
