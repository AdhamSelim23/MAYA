"""Semantic Scholar config defaults with API key."""

from __future__ import annotations

import pytest

from maya_papers_mcp import config as cfg


def test_min_interval_one_second_with_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "k")
    monkeypatch.delenv("SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC", raising=False)
    assert cfg.get_semantic_scholar_min_interval_sec() == 1.0


def test_min_interval_slower_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEMANTIC_SCHOLAR_API_KEY", raising=False)
    monkeypatch.delenv("SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC", raising=False)
    assert cfg.get_semantic_scholar_min_interval_sec() == 3.0
