"""Tests for Semantic Scholar reference fetching (mocked HTTP)."""

from __future__ import annotations

import pytest

from maya_papers_mcp.semantic_scholar_client import fetch_paper_references


def test_fetch_paper_references_parses_contexts_and_paginates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, str]] = []

    def fake_fetch(url: str, params: dict[str, str], headers: dict[str, str]) -> dict:
        calls.append(dict(params))
        offset = int(params.get("offset", "0"))
        if offset == 0:
            rows = [
                {
                    "contexts": ["ctx1", "ctx2"],
                    "isInfluential": False,
                    "citedPaper": {
                        "title": "Core Ref",
                        "year": 2019,
                        "authors": [{"name": "Alice"}],
                        "externalIds": {"DOI": "10.1/core"},
                        "citationCount": 12,
                    },
                },
                {
                    "contexts": [],
                    "isInfluential": True,
                    "citedPaper": {
                        "title": "Influential Ref",
                        "year": 2018,
                        "authors": [],
                        "externalIds": {},
                        "citationCount": 99_999,
                    },
                },
            ]
            while len(rows) < 100:
                rows.append(
                    {
                        "contexts": [],
                        "isInfluential": False,
                        "citedPaper": {
                            "title": f"Padding {len(rows)}",
                            "year": 2000,
                            "authors": [],
                            "externalIds": {},
                            "citationCount": 0,
                        },
                    }
                )
            return {"data": rows}
        if offset == 100:
            return {
                "data": [
                    {
                        "contexts": ["ctx"],
                        "isInfluential": False,
                        "citedPaper": {
                            "title": "Page Two Ref",
                            "year": 2017,
                            "authors": [],
                            "externalIds": {},
                            "citationCount": 1,
                        },
                    }
                ]
            }
        return {"data": []}

    monkeypatch.setattr(
        "maya_papers_mcp.semantic_scholar_client._fetch_graph_json",
        fake_fetch,
    )

    refs = fetch_paper_references("ARXIV:1234.5678", limit=2)
    assert len(refs) == 101
    assert refs[0]["title"] == "Core Ref"
    assert refs[0]["in_paper_citation_count"] == 2
    assert refs[0]["is_influential"] is False
    assert refs[0]["_bib_order"] == 0
    assert refs[1]["title"] == "Influential Ref"
    assert refs[1]["in_paper_citation_count"] == 0
    assert refs[1]["is_influential"] is True
    page_two = next(ref for ref in refs if ref["title"] == "Page Two Ref")
    assert page_two["_bib_order"] == 100
    assert [call["offset"] for call in calls] == ["0", "100"]
