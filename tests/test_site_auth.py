"""Site access code gate."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from maya.conductor.api import site_auth


def test_health_bypasses_site_auth(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "alpha-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", "unit-test-secret")
    response = client.get("/api/health")
    assert response.status_code == 200


def test_protected_route_requires_login(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "alpha-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", "unit-test-secret")
    response = client.get("/api/conductor/readiness")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


def test_login_rejects_bad_code(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "alpha-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", "unit-test-secret")
    response = client.post("/api/auth/login", json={"access_code": "wrong"})
    assert response.status_code == 401


def test_login_sets_cookie_and_unlocks_api(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "alpha-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", "unit-test-secret")

    login = client.post("/api/auth/login", json={"access_code": "alpha-code"})
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    assert site_auth.COOKIE_NAME in login.cookies

    status = client.get("/api/auth/status")
    assert status.status_code == 200
    assert status.json()["authenticated"] is True

    readiness = client.get("/api/conductor/readiness")
    assert readiness.status_code == 200


def test_session_token_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "alpha-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", "unit-test-secret")
    token = site_auth.create_session_token(ttl_sec=600)
    assert site_auth.validate_session_token(token) is True
    assert site_auth.validate_session_token("bad.token.value") is False
