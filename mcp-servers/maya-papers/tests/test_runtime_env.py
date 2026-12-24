"""Per-call credential overlay."""

from __future__ import annotations

import threading

from maya_papers_mcp.runtime_env import getenv, override_env


def test_isolated_overlay_hides_server_credentials(monkeypatch) -> None:
    monkeypatch.setenv("OPENALEX_API_KEY", "fake-server-key")
    monkeypatch.setenv("HTTP_TIMEOUT_SEC", "7")
    with override_env({}, isolated=True):
        assert getenv("OPENALEX_API_KEY") is None
        assert getenv("HTTP_TIMEOUT_SEC") == "7"
        with override_env({"X": "1"}):
            assert getenv("OPENALEX_API_KEY") is None
    assert getenv("OPENALEX_API_KEY") == "fake-server-key"


def test_overlay_is_invisible_to_other_threads() -> None:
    seen: list[str | None] = []
    with override_env({"SEMANTIC_SCHOLAR_API_KEY": "fake-visitor-key"}):
        thread = threading.Thread(target=lambda: seen.append(getenv("SEMANTIC_SCHOLAR_API_KEY")))
        thread.start()
        thread.join()
    assert "fake-visitor-key" not in seen
