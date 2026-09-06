"""Tests for OpenAlex config sanitization."""

from __future__ import annotations

from maya_papers_mcp.config import _sanitize_openalex_api_key, get_openalex_api_key


def test_sanitize_rejects_curl_example() -> None:
    bad = 'curl "https://api.openalex.org/works?api_key=YOUR_KEY"'
    assert _sanitize_openalex_api_key(bad) == ""


def test_sanitize_accepts_plain_key() -> None:
    assert _sanitize_openalex_api_key("abcd1234efgh5678") == "abcd1234efgh5678"


def test_get_openalex_api_key_ignores_invalid_env(monkeypatch) -> None:
    monkeypatch.setenv(
        "OPENALEX_API_KEY",
        'curl "https://api.openalex.org/works?api_key=YOUR_KEY"',
    )
    assert get_openalex_api_key() == ""
