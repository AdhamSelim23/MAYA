"""Public mode must not leak or persist visitor settings on shared disk."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from maya.conductor import research_settings as rs


def test_research_settings_get_returns_defaults_in_public_mode(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    leaked = tmp_path / "research_settings.json"
    leaked.write_text(
        '{"version":1,"deep_search_refs_per_paper":9,'
        '"max_results_per_searcher":99,"grader_mode":"strict",'
        '"strict_score_cutoff_pct":90}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("MAYA_RESEARCH_SETTINGS_PATH", str(leaked))

    response = client.get("/api/conductor/research-settings")
    assert response.status_code == 200
    body = response.json()
    assert (
        body["deep_search_refs_per_paper"]
        == rs.default_research_settings()["deep_search_refs_per_paper"]
    )
    assert body["grader_mode"] == "balanced"


def test_research_settings_put_does_not_write_disk(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "research_settings.json"
    monkeypatch.setenv("MAYA_RESEARCH_SETTINGS_PATH", str(path))

    response = client.put(
        "/api/conductor/research-settings",
        json={
            "version": 1,
            "deep_search_refs_per_paper": 3,
            "max_results_per_searcher": 12,
            "grader_mode": "open",
            "strict_score_cutoff_pct": 40,
        },
    )
    assert response.status_code == 200
    assert response.json()["grader_mode"] == "open"
    assert not path.exists()


def test_llm_settings_get_blank_in_public_mode(client: TestClient) -> None:
    response = client.get("/api/conductor/llm-settings")
    assert response.status_code == 200
    body = response.json()
    assert body["api_key"] == ""
    assert body["api_key_set"] is False
    assert "settings_path" not in body
