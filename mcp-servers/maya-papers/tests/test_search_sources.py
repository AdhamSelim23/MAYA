"""Tests for active-source literature search."""

from __future__ import annotations

from unittest.mock import patch

from maya_papers_mcp.search_sources import search_enabled_sources


@patch("maya_papers_mcp.search_sources.search_openalex")
@patch("maya_papers_mcp.search_sources.active_source_id", return_value="openalex")
def test_search_uses_single_active_source(mock_active, mock_openalex) -> None:
    mock_openalex.return_value = [
        {
            "title": "OpenAlex paper",
            "abstract": "a",
            "doi": "10.1/openalex",
            "source_db": "openalex",
            "id": "openalex:W1",
        }
    ]
    results, used = search_enabled_sources("llm latency", 10)
    assert used == ["openalex"]
    assert len(results) == 1
    mock_openalex.assert_called_once_with("llm latency", 10)


@patch("maya_papers_mcp.search_sources.search_semantic_scholar")
@patch("maya_papers_mcp.search_sources.search_arxiv")
@patch("maya_papers_mcp.search_sources.active_source_id", return_value="arxiv")
def test_search_does_not_query_other_sources(mock_active, mock_arxiv, mock_s2) -> None:
    mock_arxiv.return_value = [
        {
            "title": "Arxiv paper",
            "abstract": "a",
            "doi": "10.1/arxiv",
            "source_db": "arxiv",
            "id": "arxiv:1",
        }
    ]
    results, used = search_enabled_sources("llm latency", 10)
    assert used == ["arxiv"]
    assert len(results) == 1
    mock_arxiv.assert_called_once()
    mock_s2.assert_not_called()
