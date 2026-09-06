"""Tests for Unpaywall client (mocked HTTP)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from maya_papers_mcp.unpaywall_client import lookup_doi

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = json.loads((FIXTURES / "sample_unpaywall.json").read_text(encoding="utf-8"))


class _MockResponse:
    def __init__(self, data: dict, status_code: int = 200) -> None:
        self._data = data
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)

    def json(self) -> dict:
        return self._data


class _MockClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        pass

    def get(self, url: str, params: dict | None = None):
        _ = url, params
        return _MockResponse(SAMPLE)


def test_lookup_doi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setattr("maya_papers_mcp.unpaywall_client.httpx.Client", _MockClient)

    out = lookup_doi("10.1000/xyz123")
    assert out["pdf_url"].endswith(".pdf")
    assert out["paper"]["title"] == "Efficient Transformers on Edge Devices"
    assert out["arxiv_id_hint"] == "2401.12345"
