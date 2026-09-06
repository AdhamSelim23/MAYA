"""Request access-log middleware (no secrets)."""

from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def test_api_requests_emit_json_access_log(client: TestClient) -> None:
    handler = _ListHandler()
    access = logging.getLogger("maya.access")
    access.addHandler(handler)
    access.setLevel(logging.INFO)
    try:
        response = client.get("/api/health")
    finally:
        access.removeHandler(handler)

    assert response.status_code == 200
    assert handler.messages, "expected at least one maya.access log line"
    payload = json.loads(handler.messages[-1])
    assert payload["event"] == "http_request"
    assert payload["method"] == "GET"
    assert payload["path"] == "/api/health"
    assert payload["status"] == 200
    assert "duration_ms" in payload
    assert "api_key" not in handler.messages[-1].lower()
