"""Shared fixtures for MAYA conductor / public-mode smoke tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from maya.conductor.api import sessions, startup_checks, user_upload_store


@pytest.fixture(autouse=True)
def _public_mode_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Keep CI/local smoke tests deterministic and off shared disk."""

    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "0")
    monkeypatch.setenv("MAYA_RATE_LIMIT_ENABLED", "0")
    monkeypatch.delenv("MAYA_SITE_ACCESS_CODE", raising=False)
    monkeypatch.delenv("MAYA_SITE_AUTH_SECRET", raising=False)
    monkeypatch.setenv("MAYA_ALLOW_INSECURE_OPEN_ACCESS", "1")
    # Startup deletes settings files and leftover uploads: never the developer's own.
    monkeypatch.setenv("MAYA_LLM_SETTINGS_PATH", str(tmp_path / "llm_settings.json"))
    monkeypatch.setenv("MAYA_MCP_SETTINGS_PATH", str(tmp_path / "mcp_settings.json"))
    monkeypatch.setenv("MAYA_RESEARCH_SETTINGS_PATH", str(tmp_path / "research_settings.json"))
    monkeypatch.setattr(user_upload_store, "_UPLOAD_ROOT", tmp_path / "uploads")
    # Startup also removes server credentials from the environment; restore after.
    for name in startup_checks._SERVER_SECRET_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("MAYA_PAPERS_NO_DOTENV", raising=False)
    monkeypatch.delenv("MAYA_TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("MAYA_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MAYA_LLM_BASE_URL_ALLOWLIST", raising=False)
    yield
    sessions.clear_sessions_for_tests()


@pytest.fixture()
def client() -> TestClient:
    from maya.conductor.api.server import app

    with TestClient(app) as test_client:
        yield test_client
