"""
Load, validate, and persist MCP database provider settings (GUI + MCP server).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from maya import config
from maya.conductor.mcp_key_validation import (
    is_valid_openalex_api_key,
    openalex_api_key_validation_error,
)
from maya.conductor.mcp_providers import (
    MCP_DATABASE_PROVIDERS,
    default_api_url,
    default_mcp_settings,
    provider_by_id,
)
from maya.safe_errors import PublicError

_SETTINGS_LOCK = threading.RLock()


def _default_settings_path() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "mcp_settings.json"


def settings_path() -> Path:
    raw = (os.environ.get("MAYA_MCP_SETTINGS_PATH") or "").strip()
    if raw:
        return Path(raw)
    return _default_settings_path()


def _ensure_parent() -> None:
    settings_path().parent.mkdir(parents=True, exist_ok=True)


def _merge_provider(
    provider_id: str,
    incoming: dict[str, Any] | None,
    *,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = provider_by_id(provider_id)
    if spec is None:
        raise PublicError(f"unknown MCP provider: {provider_id}")

    base = default_mcp_settings()["providers"][provider_id]
    if existing:
        base = {**base, **existing}
    known = {"enabled", *(field["key"] for field in spec.get("fields") or [])}
    merged = {**base, **{k: v for k, v in (incoming or {}).items() if k in known}}

    if config.client_credentials_only():
        # Visitors never choose where the server connects, and the public build
        # searches OpenAlex only (a Semantic Scholar key is kept for references).
        merged["enabled"] = provider_id == "openalex"
        merged["api_url"] = default_api_url(provider_id)

    merged["enabled"] = bool(merged.get("enabled", provider_id == "openalex"))

    for field in spec.get("fields") or []:
        key = field["key"]
        raw = merged.get(key)
        if raw is None:
            merged[key] = field.get("default", "")
        else:
            merged[key] = str(raw).strip()

        if field.get("required") and not merged[key] and merged.get("enabled"):
            raise PublicError(f"{provider_id}.{key} is required when enabled")

        if field.get("field_type") == "url" and merged[key] and merged.get("enabled"):
            if not merged[key].startswith(("http://", "https://")):
                raise PublicError(f"{provider_id}.{key} must be an http(s) URL")

    if provider_id == "openalex" and merged.get("api_key"):
        if not is_valid_openalex_api_key(str(merged["api_key"])):
            merged["api_key"] = ""

    return merged


def normalize_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and fill defaults for a settings document."""

    if not raw:
        return default_mcp_settings()

    incoming_providers = raw.get("providers") if isinstance(raw, dict) else None
    if not isinstance(incoming_providers, dict):
        incoming_providers = {}

    out = default_mcp_settings()
    for spec in MCP_DATABASE_PROVIDERS:
        pid = spec["id"]
        out["providers"][pid] = _merge_provider(
            pid,
            incoming_providers.get(pid) if isinstance(incoming_providers.get(pid), dict) else None,
        )

    enabled = [pid for pid, cfg in out["providers"].items() if cfg.get("enabled")]
    if not enabled:
        raise PublicError("exactly one MCP database provider must be selected")

    if len(enabled) > 1:
        keep: str | None = None
        for spec in MCP_DATABASE_PROVIDERS:
            if spec["id"] in enabled:
                keep = spec["id"]
                break
        if keep is None:
            keep = enabled[0]
        for pid in out["providers"]:
            out["providers"][pid]["enabled"] = pid == keep

    raw_email = raw.get("unpaywall_email") if isinstance(raw, dict) else ""
    email = str(raw_email or "").strip()
    if email.lower() in ("none", "null"):
        email = ""
    out["unpaywall_email"] = email

    return out


def load_mcp_settings(*, create_default: bool = True) -> dict[str, Any]:
    if config.client_credentials_only():
        return default_mcp_settings()

    path = settings_path()
    with _SETTINGS_LOCK:
        if not path.is_file():
            defaults = default_mcp_settings()
            if create_default:
                save_mcp_settings(defaults)
            return defaults
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_mcp_settings()
        return normalize_settings(raw)


def _preserve_secret_fields(
    incoming: dict[str, Any],
    existing: dict[str, Any],
) -> dict[str, Any]:
    """Keep stored API keys when the GUI submits an empty masked field."""

    providers_in = incoming.get("providers")
    if not isinstance(providers_in, dict):
        return incoming

    providers_ex = existing.get("providers") if isinstance(existing, dict) else {}
    if not isinstance(providers_ex, dict):
        providers_ex = {}

    for spec in MCP_DATABASE_PROVIDERS:
        pid = spec["id"]
        inc_cfg = providers_in.get(pid)
        if not isinstance(inc_cfg, dict):
            continue
        ex_cfg = providers_ex.get(pid) if isinstance(providers_ex.get(pid), dict) else {}
        # As for the LLM key: a stored key only goes to the URL it was saved for.
        saved_url = str(ex_cfg.get("api_url") or default_api_url(pid)).strip().rstrip("/")
        new_url = str(inc_cfg.get("api_url") or saved_url).strip().rstrip("/")
        same_endpoint = new_url == saved_url
        for field in spec.get("fields") or []:
            if not field.get("secret"):
                continue
            key = field["key"]
            inc_cfg.pop(f"{key}_set", None)
            if same_endpoint and not str(inc_cfg.get(key) or "").strip() and ex_cfg.get(key):
                inc_cfg[key] = ex_cfg[key]
    return incoming


def _validate_incoming_openalex_key(settings: dict[str, Any]) -> None:
    providers = settings.get("providers")
    if not isinstance(providers, dict):
        return
    openalex = providers.get("openalex")
    if not isinstance(openalex, dict):
        return
    key = str(openalex.get("api_key") or "").strip()
    if key and not is_valid_openalex_api_key(key):
        raise PublicError(openalex_api_key_validation_error())


def prepare_mcp_settings_for_save(
    settings: dict[str, Any],
    *,
    preserve_secrets_from: dict[str, Any] | None = None,
    require_unpaywall_email: bool = False,
) -> dict[str, Any]:
    """Merge, preserve secrets, validate, and normalize without writing to disk."""

    merged = settings
    if preserve_secrets_from is not None:
        merged = _preserve_secret_fields(dict(settings), preserve_secrets_from)
    _validate_incoming_openalex_key(merged)
    normalized = normalize_settings(merged)
    if require_unpaywall_email:
        email = str(normalized.get("unpaywall_email") or "").strip()
        if not email or "@" not in email:
            raise PublicError(
                "Unpaywall email is required (used for full-text PDF access via Unpaywall)"
            )
    return normalized


def _persist_mcp_settings(normalized: dict[str, Any]) -> dict[str, Any]:
    path = settings_path()
    with _SETTINGS_LOCK:
        _ensure_parent()
        path.write_text(
            json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return normalized


def save_mcp_settings(
    settings: dict[str, Any],
    *,
    preserve_secrets_from: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized = prepare_mcp_settings_for_save(
        settings,
        preserve_secrets_from=preserve_secrets_from,
    )
    if config.client_credentials_only():
        return normalized
    return _persist_mcp_settings(normalized)


def active_source_from_settings(settings: dict[str, Any]) -> str:
    providers = settings.get("providers")
    if isinstance(providers, dict):
        for pid, cfg in providers.items():
            if isinstance(cfg, dict) and cfg.get("enabled"):
                return str(pid)
    return "openalex"


def _effective_semantic_scholar_key(s2: dict[str, Any]) -> str:
    """Configured key, else the local ``.env`` key — for the official endpoint only."""

    key = str(s2.get("api_key") or "").strip()
    if key or config.client_credentials_only():
        return key
    url = str(s2.get("api_url") or "").strip().rstrip("/")
    if url and url != default_api_url("semantic_scholar"):
        return ""
    return _semantic_scholar_key_from_env()


def _semantic_scholar_key_from_env() -> str:
    return (os.environ.get("SEMANTIC_SCHOLAR_API_KEY") or "").strip()


def ensure_semantic_scholar_from_env(
    settings: dict[str, Any] | None = None,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    """
    Apply ``SEMANTIC_SCHOLAR_API_KEY`` from the environment to MCP settings.

    When a key is present and ``MAYA_AUTO_ENABLE_SEMANTIC_SCHOLAR`` is ``1``,
    Semantic Scholar becomes the active literature provider (others disabled).
    """

    env_key = _semantic_scholar_key_from_env()
    doc = normalize_settings(settings or load_mcp_settings(create_default=False))
    if not env_key:
        return doc

    s2 = doc["providers"]["semantic_scholar"]
    changed = False
    if not str(s2.get("api_key") or "").strip():
        s2["api_key"] = env_key
        changed = True

    if os.environ.get("MAYA_AUTO_ENABLE_SEMANTIC_SCHOLAR", "0").strip().lower() not in (
        "0",
        "false",
        "no",
    ):
        for pid in doc["providers"]:
            enabled = pid == "semantic_scholar"
            if doc["providers"][pid].get("enabled") != enabled:
                doc["providers"][pid]["enabled"] = enabled
                changed = True

    if changed and persist:
        return _persist_mcp_settings(doc)
    return doc


def mcp_settings_env_overlay(
    settings: dict[str, Any] | None = None,
    *,
    settings_file: Path | None = None,
) -> dict[str, str]:
    """
    Build env vars for an MCP subprocess from settings (does not mutate os.environ).
    """

    doc = normalize_settings(settings or load_mcp_settings(create_default=False))
    active = active_source_from_settings(doc)
    # Public mode: no settings file exists; point at nothing so none is ever read.
    path = os.devnull if config.client_credentials_only() else str(settings_file or settings_path())
    out: dict[str, str] = {
        "MAYA_PAPERS_SETTINGS_PATH": path,
        "MAYA_PAPERS_SEARCH_SOURCES": active,
    }

    arxiv = doc["providers"].get("arxiv") or {}
    if arxiv.get("api_url"):
        out["ARXIV_API_URL"] = str(arxiv["api_url"])

    s2 = doc["providers"].get("semantic_scholar") or {}
    if s2.get("api_url"):
        out["SEMANTIC_SCHOLAR_API_URL"] = str(s2["api_url"])
    key = _effective_semantic_scholar_key(s2)
    if key:
        out["SEMANTIC_SCHOLAR_API_KEY"] = key
        out.setdefault("SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC", "1.0")

    from maya.config import researcher_fulltext_unlimited

    if researcher_fulltext_unlimited():
        out.setdefault("MAYA_RESEARCHER_FULLTEXT_UNLIMITED", "1")
        out.setdefault("MAYA_FULLTEXT_BODY_MAX_CHARS", "0")
    else:
        out.setdefault("MAYA_FULLTEXT_BODY_MAX_CHARS", "120000")

    openalex = doc["providers"].get("openalex") or {}
    if openalex.get("api_url"):
        out["OPENALEX_API_URL"] = str(openalex["api_url"])
    mailto = str(openalex.get("mailto") or "").strip()
    if mailto:
        out["OPENALEX_MAILTO"] = mailto
    oa_key = str(openalex.get("api_key") or "").strip()
    if oa_key and is_valid_openalex_api_key(oa_key):
        out["OPENALEX_API_KEY"] = oa_key

    email = str(doc.get("unpaywall_email") or "").strip()
    if email and email.lower() not in ("none", "null"):
        out["UNPAYWALL_EMAIL"] = email
    return out


def apply_mcp_settings_to_env(
    settings: dict[str, Any] | None = None,
    *,
    settings_file: Path | None = None,
) -> None:
    """Push enabled providers into process env for the MCP subprocess (local mode only)."""

    if config.client_credentials_only():
        return
    overlay = mcp_settings_env_overlay(settings, settings_file=settings_file)
    for key, value in overlay.items():
        os.environ[key] = value

    # Clear secrets that were removed from the active settings.
    doc = normalize_settings(settings or load_mcp_settings(create_default=False))
    s2 = doc["providers"].get("semantic_scholar") or {}
    key = _effective_semantic_scholar_key(s2)
    if not key and "SEMANTIC_SCHOLAR_API_KEY" in os.environ:
        del os.environ["SEMANTIC_SCHOLAR_API_KEY"]
    openalex = doc["providers"].get("openalex") or {}
    mailto = str(openalex.get("mailto") or "").strip()
    if not mailto and "OPENALEX_MAILTO" in os.environ:
        del os.environ["OPENALEX_MAILTO"]
    oa_key = str(openalex.get("api_key") or "").strip()
    if not (oa_key and is_valid_openalex_api_key(oa_key)) and "OPENALEX_API_KEY" in os.environ:
        del os.environ["OPENALEX_API_KEY"]


def get_unpaywall_email() -> str:
    """Return the configured Unpaywall contact email (env or saved MCP settings)."""

    if config.client_credentials_only():
        return ""

    env = (os.environ.get("UNPAYWALL_EMAIL") or "").strip()
    if env and env.lower() not in ("none", "null"):
        return env
    try:
        doc = load_mcp_settings(create_default=False)
        saved = str(doc.get("unpaywall_email") or "").strip()
        return "" if saved.lower() in ("none", "null") else saved
    except ValueError:
        return ""


def settings_for_api(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Settings payload for GUI (mask secret fields)."""

    if config.client_credentials_only() and raw is None:
        doc = default_mcp_settings()
        providers_out: dict[str, Any] = {}
        for spec in MCP_DATABASE_PROVIDERS:
            pid = spec["id"]
            cfg = dict(doc["providers"][pid])
            for field in spec.get("fields") or []:
                if not field.get("secret"):
                    continue
                key = field["key"]
                cfg[key] = ""
                cfg[f"{key}_set"] = False
            providers_out[pid] = cfg
        active = next(
            (pid for pid, cfg in doc["providers"].items() if cfg.get("enabled")),
            "arxiv",
        )
        return {
            "version": doc.get("version", 1),
            "unpaywall_email": "",
            "providers": providers_out,
            "active_source": active,
            "enabled_sources": [active],
        }

    doc = normalize_settings(raw or load_mcp_settings())
    providers_out: dict[str, Any] = {}
    for spec in MCP_DATABASE_PROVIDERS:
        pid = spec["id"]
        cfg = dict(doc["providers"][pid])
        for field in spec.get("fields") or []:
            if not field.get("secret"):
                continue
            key = field["key"]
            val = str(cfg.get(key) or "")
            cfg[f"{key}_set"] = bool(val)
            if val:
                cfg[key] = ""
        providers_out[pid] = cfg

    active = next(
        (pid for pid, cfg in doc["providers"].items() if cfg.get("enabled")),
        "arxiv",
    )

    saved_email = str(doc.get("unpaywall_email") or "").strip()
    if saved_email.lower() in ("none", "null"):
        saved_email = ""
    if config.client_credentials_only():
        effective_email = ""
    else:
        effective_email = saved_email or (os.environ.get("UNPAYWALL_EMAIL") or "").strip()

    return {
        "version": doc.get("version", 1),
        "unpaywall_email": effective_email,
        "providers": providers_out,
        "active_source": active,
        "enabled_sources": [active],
    }
