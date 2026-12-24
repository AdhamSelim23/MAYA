"""Tests for Semantic Scholar client (mocked HTTP)."""

from __future__ import annotations

from contextlib import contextmanager

import httpx
import pytest
from maya_papers_mcp.semantic_scholar_client import search_semantic_scholar


def test_search_semantic_scholar_retries_after_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict | None = None) -> None:
            self.status_code = status_code
            self._payload = payload or {"data": [{"paperId": "abc", "title": "T", "authors": []}]}
            self.headers: dict[str, str] = {}
            self.request = httpx.Request("GET", "https://example.test/search")

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=self.request, response=self)  # type: ignore[arg-type]

        def json(self) -> dict:
            return self._payload

    class FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, params: dict[str, str]) -> FakeResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                return FakeResponse(429)
            return FakeResponse(200)

    monkeypatch.setattr("maya_papers_mcp.safe_http.httpx.Client", FakeClient)

    @contextmanager
    def _noop_slot(*_args: object) -> object:
        yield

    monkeypatch.setattr(
        "maya_papers_mcp.semantic_scholar_client.semantic_scholar_rate_slot",
        _noop_slot,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.semantic_scholar_client.bump_semantic_scholar_cooldown",
        lambda _s: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.semantic_scholar_client._retry_after_sec",
        lambda _r, attempt=0: 0.01,
    )

    results = search_semantic_scholar("test query", 1)
    assert len(results) == 1
    assert calls == 2
