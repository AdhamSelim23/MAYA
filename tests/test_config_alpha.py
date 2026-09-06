"""Alpha / public config flag behavior."""

from __future__ import annotations

import pytest

from maya import config


def test_team2_independent_of_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "0")
    monkeypatch.setenv("MAYA_TEAM2_ENABLED", "1")
    assert config.is_memory_enabled() is False
    assert config.client_credentials_only() is True
    assert config.alpha_sequential_fulltext() is True
    assert config.is_team2_enabled() is True

    monkeypatch.setenv("MAYA_TEAM2_ENABLED", "0")
    assert config.is_team2_enabled() is False


def test_memory_on_disables_public_client_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    assert config.client_credentials_only() is False
    assert config.alpha_sequential_fulltext() is False
