"""
Runtime MCP database settings shared by Conductor and maya-papers MCP server.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from maya_papers_mcp.runtime_env import getenv, overlay_settings


def _settings_path() -> Path:
    raw = (getenv("MAYA_PAPERS_SETTINGS_PATH") or "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[4] / "data" / "mcp_settings.json"


def load_runtime_settings() -> dict[str, Any]:
    """Load settings JSON; fall back to OpenAlex defaults."""

    isolated, bound = overlay_settings()
    if bound is not None:
        return bound
    if isolated:
        return _default_runtime_settings()

    path = _settings_path()
    if not path.is_file():
        return _default_runtime_settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return _default_runtime_settings()


def _default_runtime_settings() -> dict[str, Any]:
    return {
        "version": 1,
        "providers": {
            "arxiv": {
                "enabled": False,
                "api_url": "https://export.arxiv.org/api/query",
            },
            "semantic_scholar": {
                "enabled": False,
                "api_url": "https://api.semanticscholar.org/graph/v1",
                "api_key": "",
            },
            "openalex": {
                "enabled": True,
                "api_url": "https://api.openalex.org",
                "api_key": "",
                "mailto": "",
            },
        },
    }


FULLTEXT_FALLBACK_ORDER = ("openalex", "semantic_scholar", "arxiv")


def fulltext_fallback_provider_ids() -> list[str]:
    """
    Literature providers to try for PDF resolution after Unpaywall.

    Includes every MCP database present in settings (enabled or not), plus arXiv.
    PDF collection is independent of the active Team 1 search source.
    """

    doc = load_runtime_settings()
    providers = doc.get("providers") if isinstance(doc, dict) else {}
    if not isinstance(providers, dict):
        providers = {}

    out: list[str] = []
    for pid in FULLTEXT_FALLBACK_ORDER:
        if pid == "arxiv":
            out.append(pid)
            continue
        if isinstance(providers.get(pid), dict):
            out.append(pid)
    return out


def enabled_source_ids() -> list[str]:
    """Return the active source as a one-item list (legacy env shape)."""

    return [active_source_id()]


def active_source_id() -> str:
    env = (getenv("MAYA_PAPERS_SEARCH_SOURCES") or "").strip()
    if env:
        parts = [part.strip() for part in env.split(",") if part.strip()]
        if parts:
            return parts[0]

    doc = load_runtime_settings()
    providers = doc.get("providers") if isinstance(doc, dict) else {}
    if not isinstance(providers, dict):
        return "openalex"

    enabled = [
        pid for pid, cfg in providers.items() if isinstance(cfg, dict) and cfg.get("enabled")
    ]
    if enabled:
        return enabled[0]
    return "openalex"


def provider_config(provider_id: str) -> dict[str, Any]:
    doc = load_runtime_settings()
    providers = doc.get("providers") if isinstance(doc, dict) else {}
    if isinstance(providers, dict) and isinstance(providers.get(provider_id), dict):
        return dict(providers[provider_id])
    return {}
