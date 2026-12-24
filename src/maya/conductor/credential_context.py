"""
Per-run credential scope for multi-user public deployments.

Public/client mode registers credentials in ``run_credentials`` and binds them
for the job (ContextVar). The orchestrator copies ``maya_cred_id`` into LangGraph
``configurable`` so parallel graph workers resolve the same visitor keys without
sharing process ``os.environ``.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from maya.conductor.run_credentials import (
    CONFIG_KEY,
    bind_run_credentials,
    get_active_cred_id,
)

_CREDENTIAL_ENV_LOCK = threading.RLock()

_CREDENTIAL_ENV_KEYS = (
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "OPENAI_API_KEY",
    "UNPAYWALL_EMAIL",
    "MAYA_PAPERS_SETTINGS_PATH",
    "MAYA_PAPERS_SEARCH_SOURCES",
    "ARXIV_API_URL",
    "SEMANTIC_SCHOLAR_API_URL",
    "SEMANTIC_SCHOLAR_API_KEY",
    "SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC",
    "OPENALEX_API_URL",
    "OPENALEX_MAILTO",
    "OPENALEX_API_KEY",
    "MAYA_RESEARCHER_FULLTEXT_UNLIMITED",
    "MAYA_FULLTEXT_BODY_MAX_CHARS",
)


def _snapshot_env(keys: tuple[str, ...] = _CREDENTIAL_ENV_KEYS) -> dict[str, str | None]:
    return {key: os.environ.get(key) for key in keys}


def _restore_env(saved: dict[str, str | None]) -> None:
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _reset_shared_mcp_session() -> None:
    """Close the persistent MCP stdio session (must run on the research loop)."""

    try:
        from maya.teams.research.mcp.client import (
            reset_persistent_mcp_session,
            run_on_research_loop,
        )

        run_on_research_loop(reset_persistent_mcp_session())
    except Exception:
        pass


@contextmanager
def _env_credentials_context(
    llm_settings: dict[str, Any] | None,
    mcp_settings: dict[str, Any] | None,
):
    """Apply credentials to the environment, then restore the prior values."""

    from maya import config

    if (not llm_settings and not mcp_settings) or config.client_credentials_only():
        # Public mode must never put a visitor's credentials in the environment.
        yield
        return

    with _CREDENTIAL_ENV_LOCK:
        saved = _snapshot_env()
        try:
            if llm_settings:
                from maya.conductor.llm_settings import apply_llm_settings_to_env

                apply_llm_settings_to_env(llm_settings)
            if mcp_settings:
                from maya.conductor.mcp_settings import apply_mcp_settings_to_env

                apply_mcp_settings_to_env(mcp_settings)
            yield
        finally:
            _restore_env(saved)


@contextmanager
def session_credentials_context(
    llm_settings: dict[str, Any] | None,
    mcp_settings: dict[str, Any] | None,
    research_settings: dict[str, Any] | None = None,
) -> Iterator[str | None]:
    """
    Bind per-run credentials for one Conductor job.

    Yields ``cred_id`` in public/client mode (attach to LangGraph configurable).
    Yields ``None`` in local/shared-env mode.
    """

    from maya import config
    from maya.conductor.research_settings import research_settings_override

    if config.client_credentials_only():
        try:
            with bind_run_credentials(llm_settings, mcp_settings, research_settings) as cred_id:
                with research_settings_override(research_settings):
                    yield cred_id
        finally:
            _reset_shared_mcp_session()
        return

    try:
        with research_settings_override(research_settings):
            with _env_credentials_context(llm_settings, mcp_settings):
                yield None
    finally:
        _reset_shared_mcp_session()


@contextmanager
def temporary_credentials_context(
    llm_settings: dict[str, Any] | None = None,
    mcp_settings: dict[str, Any] | None = None,
):
    """
    Apply credentials briefly (e.g. a connection test) without persisting them.
    """

    from maya import config

    if config.client_credentials_only():
        with bind_run_credentials(llm_settings, mcp_settings, None):
            yield
        return

    with _env_credentials_context(llm_settings, mcp_settings):
        yield


@contextmanager
def papers_client_context() -> Iterator[None]:
    """
    Let this thread call ``maya_papers_mcp`` clients with the active run's keys.

    In public mode the server's own provider credentials are hidden, also when no
    run is active. In local mode the environment already holds the user's settings.
    """

    from maya import config
    from maya.conductor.run_credentials import get_active_mcp_settings

    if not config.client_credentials_only():
        yield
        return
    with papers_settings_overlay(get_active_mcp_settings()):
        yield


@contextmanager
def papers_settings_overlay(
    settings: dict[str, Any] | None,
    extra: dict[str, str] | None = None,
) -> Iterator[None]:
    """Bind explicit provider settings for this thread, isolated from ``os.environ``."""

    from maya_papers_mcp.runtime_env import override_env

    from maya.conductor.mcp_settings import mcp_settings_env_overlay, normalize_settings

    values = mcp_settings_env_overlay(settings) if settings else {}
    doc = normalize_settings(settings) if settings else None
    with override_env({**values, **(extra or {})}, isolated=True, settings=doc):
        yield


def active_cred_id_for_graph() -> str | None:
    """Cred id to attach on LangGraph ``configurable``."""

    return get_active_cred_id()


__all__ = [
    "CONFIG_KEY",
    "active_cred_id_for_graph",
    "papers_client_context",
    "papers_settings_overlay",
    "session_credentials_context",
    "temporary_credentials_context",
]
