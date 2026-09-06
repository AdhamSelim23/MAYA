"""Tests for OpenAlex client parsing."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from maya_papers_mcp.openalex_client import (
    _parse_work_row,
    _reconstruct_abstract,
    append_openalex_api_key,
    openalex_content_pdf_candidates_from_work,
    openalex_content_pdf_url,
    search_openalex,
)


def test_reconstruct_abstract() -> None:
    inverted = {"hello": [0], "world": [1]}
    assert _reconstruct_abstract(inverted) == "hello world"


def test_parse_work_row() -> None:
    row = {
        "id": "https://openalex.org/W123",
        "title": "Test paper",
        "doi": "https://doi.org/10.1234/test",
        "publication_year": 2024,
        "abstract_inverted_index": {"sample": [0], "abstract": [1]},
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "open_access": {"oa_url": "https://example.org/paper.pdf"},
    }
    record = _parse_work_row(row)
    assert record is not None
    assert record["title"] == "Test paper"
    assert record["doi"] == "10.1234/test"
    assert record["year"] == 2024
    assert record["authors"] == ["Ada Lovelace"]
    assert record["abstract"] == "sample abstract"
    assert record["source_db"] == "openalex"


@patch("maya_papers_mcp.openalex_client.httpx.Client")
@patch("maya_papers_mcp.openalex_client.get_openalex_api_key", return_value="secret-key")
def test_search_sends_api_key_query_param(mock_key, mock_client_cls) -> None:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"results": []}
    client = MagicMock()
    client.__enter__.return_value = client
    client.get.return_value = response
    mock_client_cls.return_value = client

    search_openalex("transformers", 5)

    _, kwargs = client.get.call_args
    assert kwargs["params"]["api_key"] == "secret-key"


@patch("maya_papers_mcp.openalex_client.get_openalex_api_key", return_value="secret-key")
def test_openalex_content_pdf_url_includes_api_key(mock_key) -> None:
    _ = mock_key
    url = openalex_content_pdf_url("W123")
    assert url == "https://content.openalex.org/works/W123.pdf?api_key=secret-key"


@patch("maya_papers_mcp.openalex_client.get_openalex_api_key", return_value="secret-key")
def test_openalex_content_candidates_from_work(mock_key) -> None:
    _ = mock_key
    work = {
        "id": "https://openalex.org/W555",
        "content_urls": {
            "pdf": "https://content.openalex.org/works/W555.pdf",
            "grobid_xml": "https://content.openalex.org/works/W555.grobid-xml",
        },
    }
    candidates = openalex_content_pdf_candidates_from_work(work)
    urls = [row[0] for row in candidates]
    formats = [row[1] for row in candidates]
    assert any("W555.pdf" in url and "api_key=secret-key" in url for url in urls)
    assert "pdf" in formats
    assert "tei_xml" in formats


def test_append_openalex_api_key_preserves_existing_query() -> None:
    url = append_openalex_api_key("https://content.openalex.org/works/W1.pdf?api_key=already")
    assert url.endswith("api_key=already")
