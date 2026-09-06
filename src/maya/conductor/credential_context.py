"""
Per-run credential scope for multi-user public deployments.

When credentials are client-only, each Conductor session applies its own LLM/MCP
settings to the process environment only for the duration of that background job.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any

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
    """
    Close the persistent MCP stdio session so the next job uses fresh credentials.

    The session and its subprocess transport are owned by the dedicated research
    event loop, so the close MUST run on that same loop. Running it on any other
    loop (e.g. ``asyncio.run``) hangs forever on the subprocess streams, which
    would prevent the finished job from ever setting ``job_running=False``.
    """

    try:
        from maya.teams.research.mcp.client import (
            reset_persistent_mcp_session,
            run_on_research_loop,
        )

        run_on_research_loop(reset_persistent_mcp_session())
    except Exception:  # noqa: BLE001
        pass


@contextmanager
def _env_credentials_context(
    llm_settings: dict[str, Any] | None,
    mcp_settings: dict[str, Any] | None,
):
    """Apply credentials to the environment, then restore the prior values."""

    if not llm_settings and not mcp_settings:
        yield
        return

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
):
    """
    Apply session credentials for one Conductor job, then restore prior env.

    Also resets the shared MCP subprocess session afterwards so the next job
    picks up fresh credentials. The reset runs on the research loop that owns
    the subprocess (see ``_reset_shared_mcp_session``).
    """

    try:
        with _env_credentials_context(llm_settings, mcp_settings):
            yield
    finally:
        _reset_shared_mcp_session()


@contextmanager
def temporary_credentials_context(
    llm_settings: dict[str, Any] | None = None,
    mcp_settings: dict[str, Any] | None = None,
):
    """
    Apply credentials briefly (e.g. a connection test) without persisting them.

    Unlike ``session_credentials_context`` this does NOT reset the shared MCP
    session: a connection test only uses direct HTTP clients (never the stdio
    subprocess), and resetting it from a request worker thread can hang on the
    subprocess streams that another thread/loop owns — which previously froze
    the "Testing connection…" save for both LLM and MCP settings.
    """

    with _env_credentials_context(llm_settings, mcp_settings):
        yield
