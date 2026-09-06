"""Public health and readiness smoke checks."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "conductor"
    assert body["version"] == "0.2.0"


def test_auth_status_when_disabled(client: TestClient) -> None:
    response = client.get("/api/auth/status")
    assert response.status_code == 200
    body = response.json()
    assert body["required"] is False
    assert body["authenticated"] is True


def test_readiness_shape(client: TestClient) -> None:
    response = client.get("/api/conductor/readiness")
    assert response.status_code == 200
    body = response.json()
    assert "ready" in body
    assert "llm_settings" in body
    assert "mcp_settings" in body
    assert body["client_credentials_only"] is True
