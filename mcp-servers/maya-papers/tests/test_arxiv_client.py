"""Tests for arXiv client (mocked HTTP)."""

from __future__ import annotations

from pathlib import Path

import pytest

from maya_papers_mcp.arxiv_client import (
    ARXIV_SEARCH_BATCH_SIZE,
    build_arxiv_search_query,
    search_arxiv,
)

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_ATOM = (FIXTURES / "sample_arxiv_atom.xml").read_text(encoding="utf-8")


def test_build_arxiv_search_query_and() -> None:
    q = build_arxiv_search_query("transformer edge devices")
    assert "+AND+" not in q
    assert " OR " in q or " AND " in q
    assert q.startswith("all:")


def test_build_arxiv_search_query_id_list() -> None:
    assert build_arxiv_search_query("2401.12345") == "id_list=2401.12345"


def test_search_arxiv_parses_atom(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(_params: dict[str, str]) -> str:
        return SAMPLE_ATOM

    monkeypatch.setattr("maya_papers_mcp.arxiv_client._fetch_atom_xml", fake_fetch)
    results = search_arxiv("transformers", 5)
    assert len(results) == 1
    assert results[0]["title"] == "Efficient Transformers on Edge Devices"
    assert results[0]["doi"] == "10.1000/xyz123"
    assert results[0]["id"] == "arxiv:2401.12345v1"
    assert results[0]["source_db"] == "arxiv"


def _atom_feed_with_entries(count: int) -> str:
    entries = "\n".join(
        f"""  <entry>
    <id>http://arxiv.org/abs/2401.{10000 + i:05d}v1</id>
    <title>Paper {i}</title>
    <summary>Abstract {i}</summary>
    <published>2024-01-15T00:00:00Z</published>
    <author><name>Author {i}</name></author>
  </entry>"""
        for i in range(count)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"{entries}\n</feed>"
    )


def test_search_arxiv_uses_batches_of_ten(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, str]] = []

    def fake_fetch(params: dict[str, str]) -> str:
        calls.append(dict(params))
        n = int(params["max_results"])
        return _atom_feed_with_entries(n)

    monkeypatch.setattr("maya_papers_mcp.arxiv_client._fetch_atom_xml", fake_fetch)
    monkeypatch.setattr("maya_papers_mcp.arxiv_client.wait_for_arxiv", lambda: None)
    results = search_arxiv("transformers", 25)

    assert len(results) == 25
    assert len(calls) == 3
    assert calls[0] == {
        "search_query": build_arxiv_search_query("transformers"),
        "start": "0",
        "max_results": str(ARXIV_SEARCH_BATCH_SIZE),
    }
    assert calls[1]["start"] == "10"
    assert calls[1]["max_results"] == str(ARXIV_SEARCH_BATCH_SIZE)
    assert calls[2]["start"] == "20"
    assert calls[2]["max_results"] == "5"


def test_search_arxiv_id_list_single_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, str]] = []

    def fake_fetch(params: dict[str, str]) -> str:
        calls.append(dict(params))
        return SAMPLE_ATOM

    monkeypatch.setattr("maya_papers_mcp.arxiv_client._fetch_atom_xml", fake_fetch)
    search_arxiv("2401.12345", 1)

    assert len(calls) == 1
    assert calls[0]["max_results"] == "1"
