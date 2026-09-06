"""Shared fixtures for MAYA conductor / public-mode smoke tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _public_mode_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep CI/local smoke tests deterministic and off shared disk."""

    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "0")
    monkeypatch.setenv("MAYA_RATE_LIMIT_ENABLED", "0")
    monkeypatch.delenv("MAYA_SITE_ACCESS_CODE", raising=False)
    monkeypatch.delenv("MAYA_SITE_AUTH_SECRET", raising=False)


@pytest.fixture()
def client() -> TestClient:
    from maya.conductor.api.server import app

    with TestClient(app) as test_client:
        yield test_client
