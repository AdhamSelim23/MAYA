"""
Load, validate, and persist LLM (OpenAI-compatible) settings for the GUI.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from maya import config
from maya.safe_errors import PublicError

_SETTINGS_LOCK = threading.RLock()


def _default_settings_path() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "llm_settings.json"


def settings_path() -> Path:
    raw = (os.environ.get("MAYA_LLM_SETTINGS_PATH") or "").strip()
    if raw:
        return Path(raw)
    return _default_settings_path()


def _ensure_parent() -> None:
    settings_path().parent.mkdir(parents=True, exist_ok=True)


def default_llm_settings() -> dict[str, Any]:
    """Defaults from current environment (``.env``) when no saved file exists."""

    api_key = ""
    if not config.client_credentials_only():
        api_key = config.get_openai_api_key() or ""

    return {
        "version": 1,
        "model": config.get_openai_model_name(),
        "base_url": config.get_openai_base_url() or "",
        "api_key": api_key,
    }


def normalize_llm_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return default_llm_settings()

    base = default_llm_settings()
    model = str(raw.get("model") if raw.get("model") is not None else base["model"]).strip()
    base_url = str(
        raw.get("base_url") if raw.get("base_url") is not None else base["base_url"]
    ).strip()
    api_key = str(raw.get("api_key") if raw.get("api_key") is not None else base["api_key"]).strip()

    if not model:
        raise PublicError("model is required")

    if base_url and not base_url.startswith(("http://", "https://")):
        raise PublicError("base_url must be an http(s) URL when set")

    if config.client_credentials_only() and not config.is_allowed_public_base_url(base_url):
        raise PublicError(
            "This site does not allow that base URL. Leave it empty to use the OpenAI API."
        )

    if api_key.lower().startswith("replace") or "placeholder" in api_key.lower():
        api_key = ""

    return {
        "version": int(raw.get("version") or 1),
        "model": model,
        "base_url": base_url.rstrip("/") if base_url else "",
        "api_key": api_key,
    }


def load_llm_settings(*, create_default: bool = True) -> dict[str, Any]:
    if config.client_credentials_only():
        return default_llm_settings()

    path = settings_path()
    with _SETTINGS_LOCK:
        if not path.is_file():
            defaults = default_llm_settings()
            if create_default:
                save_llm_settings(defaults)
            return defaults
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_llm_settings()
        return normalize_llm_settings(raw)


def _preserve_api_key(incoming: dict[str, Any], existing: dict[str, Any]) -> dict[str, Any]:
    """
    Keep the stored key when the form leaves it empty and the endpoint is unchanged.

    A key is only ever sent to the base URL it was saved for; otherwise anyone who
    can change the URL could have the key delivered to a server of their choice.
    """

    saved_base = str(existing.get("base_url") or "").strip()
    if existing and incoming.get("base_url") is None:
        incoming["base_url"] = saved_base
    new_base = str(incoming.get("base_url") or "").strip()
    same_endpoint = new_base == saved_base or (
        bool(config.normalize_base_url(new_base))
        and config.normalize_base_url(new_base) == config.normalize_base_url(saved_base)
    )
    if (
        same_endpoint
        and not str(incoming.get("api_key") or "").strip()
        and str(existing.get("api_key") or "").strip()
    ):
        incoming["api_key"] = existing["api_key"]
    # Never leave it unset: ``normalize_llm_settings`` would fill in the environment's key.
    incoming["api_key"] = incoming.get("api_key") or ""
    incoming.pop("api_key_set", None)
    return incoming


def prepare_llm_settings_for_save(
    settings: dict[str, Any],
    *,
    preserve_secrets_from: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged = dict(settings)
    if preserve_secrets_from is not None:
        merged = _preserve_api_key(merged, preserve_secrets_from)
    return normalize_llm_settings(merged)


def _persist_llm_settings(normalized: dict[str, Any]) -> dict[str, Any]:
    path = settings_path()
    with _SETTINGS_LOCK:
        _ensure_parent()
        path.write_text(
            json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return normalized


def save_llm_settings(
    settings: dict[str, Any],
    *,
    preserve_secrets_from: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized = prepare_llm_settings_for_save(
        settings,
        preserve_secrets_from=preserve_secrets_from,
    )
    if config.client_credentials_only():
        return normalized
    return _persist_llm_settings(normalized)


def apply_llm_settings_to_env(settings: dict[str, Any] | None = None) -> None:
    """Push LLM settings into process env (local mode only; overrides ``.env``)."""

    if config.client_credentials_only():
        return
    doc = normalize_llm_settings(settings or load_llm_settings(create_default=False))
    os.environ["OPENAI_MODEL"] = doc["model"]

    base_url = str(doc.get("base_url") or "").strip()
    if base_url:
        os.environ["OPENAI_BASE_URL"] = base_url
    else:
        os.environ.pop("OPENAI_BASE_URL", None)
        os.environ.pop("OPENAI_API_BASE", None)

    api_key = str(doc.get("api_key") or "").strip()
    if api_key:
        os.environ["OPENAI_API_KEY"] = api_key
    else:
        os.environ.pop("OPENAI_API_KEY", None)


def settings_for_api(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    if config.client_credentials_only() and raw is None:
        doc = default_llm_settings()
        return {
            "version": doc.get("version", 1),
            "model": doc["model"],
            "base_url": "",
            "api_key": "",
            "api_key_set": False,
        }

    doc = normalize_llm_settings(raw or load_llm_settings())
    key = str(doc.get("api_key") or "")
    return {
        "version": doc.get("version", 1),
        "model": doc["model"],
        "base_url": doc.get("base_url") or "",
        "api_key": "",
        "api_key_set": bool(key),
    }
