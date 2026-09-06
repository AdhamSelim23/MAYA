"""
Per-run credential registry for concurrent multi-user hosting.

Each research job registers its browser-supplied LLM/MCP settings under a
``cred_id``. LangGraph nodes resolve that id from ``configurable.maya_cred_id``
(or a ContextVar fallback) so parallel users never share secrets via process
``os.environ`` or a single MCP subprocess.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

_LOCK = threading.RLock()
_REGISTRY: dict[str, RunCredentialBundle] = {}
_ACTIVE_CRED_ID: ContextVar[str | None] = ContextVar("maya_active_cred_id", default=None)

CONFIG_KEY = "maya_cred_id"


@dataclass
class RunCredentialBundle:
    cred_id: str
    llm_settings: dict[str, Any] | None
    mcp_settings: dict[str, Any] | None
    research_settings: dict[str, Any] | None = None


def register_run_credentials(
    llm_settings: dict[str, Any] | None,
    mcp_settings: dict[str, Any] | None,
    research_settings: dict[str, Any] | None = None,
) -> str:
    """Store a credential bundle; returns ``cred_id`` for LangGraph config."""

    cred_id = secrets.token_urlsafe(16)
    bundle = RunCredentialBundle(
        cred_id=cred_id,
        llm_settings=dict(llm_settings) if llm_settings else None,
        mcp_settings=dict(mcp_settings) if mcp_settings else None,
        research_settings=dict(research_settings) if research_settings else None,
    )
    with _LOCK:
        _REGISTRY[cred_id] = bundle
    return cred_id


def unregister_run_credentials(cred_id: str | None) -> None:
    if not cred_id:
        return
    with _LOCK:
        _REGISTRY.pop(cred_id, None)


def get_bundle(cred_id: str | None) -> RunCredentialBundle | None:
    if not cred_id:
        return None
    with _LOCK:
        return _REGISTRY.get(cred_id)


def set_active_cred_id(cred_id: str | None):
    return _ACTIVE_CRED_ID.set(cred_id)


def reset_active_cred_id(token) -> None:
    _ACTIVE_CRED_ID.reset(token)


def get_active_cred_id() -> str | None:
    """Resolve active cred id from ContextVar or LangGraph runnable config."""

    current = _ACTIVE_CRED_ID.get()
    if current:
        return current
    try:
        from langgraph.config import get_config

        cfg = get_config() or {}
        configurable = cfg.get("configurable") or {}
        value = configurable.get(CONFIG_KEY)
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    try:
        from langchain_core.runnables.config import var_child_runnable_config

        cfg = var_child_runnable_config.get()
        if isinstance(cfg, dict):
            configurable = cfg.get("configurable") or {}
            value = configurable.get(CONFIG_KEY)
            if isinstance(value, str) and value.strip():
                return value.strip()
    except Exception:
        pass
    return None


def get_active_llm_settings() -> dict[str, Any] | None:
    bundle = get_bundle(get_active_cred_id())
    return bundle.llm_settings if bundle else None


def get_active_mcp_settings() -> dict[str, Any] | None:
    bundle = get_bundle(get_active_cred_id())
    return bundle.mcp_settings if bundle else None


def get_active_research_settings() -> dict[str, Any] | None:
    bundle = get_bundle(get_active_cred_id())
    return bundle.research_settings if bundle else None


@contextmanager
def bind_run_credentials(
    llm_settings: dict[str, Any] | None,
    mcp_settings: dict[str, Any] | None,
    research_settings: dict[str, Any] | None = None,
) -> Iterator[str]:
    """
    Register credentials for one job and set the ContextVar while in scope.

    Yields ``cred_id`` (also placed on LangGraph ``configurable`` by the orchestrator).
    """

    cred_id = register_run_credentials(llm_settings, mcp_settings, research_settings)
    token = set_active_cred_id(cred_id)
    try:
        yield cred_id
    finally:
        reset_active_cred_id(token)
        unregister_run_credentials(cred_id)
