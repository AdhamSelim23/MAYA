"""Use explicit arxiv_search_query when provided."""

from __future__ import annotations

from unittest.mock import patch

from maya_papers_mcp.arxiv_client import search_arxiv


@patch("maya_papers_mcp.arxiv_client._fetch_atom_xml")
def test_search_arxiv_uses_prebuilt_query(mock_fetch) -> None:
    mock_fetch.return_value = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom"></feed>"""

    search_arxiv(
        "long natural language with HumanEval MBPP and other terms",
        5,
        arxiv_search_query="all:Copilot AND all:GitHub",
    )
    params = mock_fetch.call_args[0][0]
    assert params["search_query"] == "all:Copilot AND all:GitHub"
