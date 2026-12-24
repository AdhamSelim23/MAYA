"""Finding a PDF through Semantic Scholar is optional, so it must not stall a run."""

from __future__ import annotations

import time

import httpx
import pytest
from maya_papers_mcp import rate_limit
from maya_papers_mcp import semantic_scholar_client as s2


@pytest.fixture()
def limited(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Semantic Scholar refuses every request; returns (requests, sleeps)."""

    requests: list[str] = []
    sleeps: list[float] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(429)

    monkeypatch.setattr(rate_limit, "_S2_LOCK_PATH", tmp_path / "s2.lock")
    monkeypatch.setattr(
        s2, "safe_client", lambda **_k: httpx.Client(transport=httpx.MockTransport(refuse))
    )
    monkeypatch.setattr(time, "sleep", sleeps.append)
    for name in ("SEMANTIC_SCHOLAR_MAX_RETRIES", "SEMANTIC_SCHOLAR_429_COOLDOWN_SEC"):
        monkeypatch.delenv(name, raising=False)
    return requests, sleeps


def test_doi_fallback_gives_up_at_once_when_rate_limited(limited) -> None:
    requests, sleeps = limited
    for doi in ("10.1/a", "10.1/b", "10.1/c"):
        with pytest.raises(TimeoutError):
            s2.fetch_semantic_scholar_by_doi(doi)
    # Later papers do not even ask while the cooldown lasts.
    assert len(requests) == 1
    assert sum(sleeps) <= 5


def test_search_still_retries_when_rate_limited(limited) -> None:
    requests, sleeps = limited
    with pytest.raises(TimeoutError):
        s2.search_semantic_scholar("q", 1)
    assert len(requests) == 5 and sum(sleeps) > 60
