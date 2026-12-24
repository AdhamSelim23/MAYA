"""Tests for fulltext resolution (mocked)."""

from __future__ import annotations

import pytest
from maya_papers_mcp.fulltext import collect_pdf_url_candidates, fetch_fulltext, resolve_pdf_url


@pytest.fixture(autouse=True)
def _no_openalex_content_api(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent accidental live OpenAlex content API calls during tests."""

    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.get_openalex_api_key",
        lambda: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.openalex_client.get_openalex_api_key",
        lambda: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_work_raw_by_doi",
        lambda _doi: None,
    )


def test_resolve_pdf_url_arxiv_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_arxiv_by_id",
        lambda _aid: {"abstract": "from arxiv"},
    )
    pdf, source, _ = resolve_pdf_url(
        url="https://arxiv.org/abs/2401.12345",
    )
    assert "arxiv.org/pdf/2401.12345" in pdf
    assert source == "arxiv"


def test_resolve_pdf_url_unpaywall(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")

    def fake_lookup(doi: str) -> dict:
        _ = doi
        return {
            "pdf_url": "https://example.org/paper.pdf",
            "landing_url": "https://example.org/",
            "arxiv_id_hint": None,
            "paper": {"abstract": "short abstract"},
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr("maya_papers_mcp.fulltext.fetch_arxiv_by_doi", lambda _doi: None)
    pdf, source, abstract = resolve_pdf_url(doi="10.1000/xyz")
    assert pdf == "https://example.org/paper.pdf"
    assert source == "unpaywall"
    assert abstract == "short abstract"


def test_resolve_pdf_url_falls_back_to_openalex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")

    def fake_lookup(doi: str) -> dict:
        _ = doi
        return {
            "pdf_url": None,
            "landing_url": "https://example.org/",
            "arxiv_id_hint": None,
            "paper": {"abstract": ""},
        }

    def fake_openalex(doi: str) -> dict:
        assert doi == "10.1186/s41239-023-00408-3"
        return {
            "title": "Policy paper",
            "abstract": "from openalex",
            "doi": doi,
            "url": "https://link.springer.com/content/pdf/10.1186/s41239-023-00408-3.pdf",
            "id": "openalex:W123",
            "source_db": "openalex",
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr("maya_papers_mcp.fulltext.fetch_openalex_by_doi", fake_openalex)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr("maya_papers_mcp.fulltext.fetch_arxiv_by_doi", lambda _doi: None)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fulltext_fallback_provider_ids",
        lambda: ["openalex", "semantic_scholar", "arxiv"],
    )

    pdf, source, abstract = resolve_pdf_url(doi="10.1186/s41239-023-00408-3")
    assert "springer.com/content/pdf" in pdf
    assert source == "openalex"
    assert abstract == "from openalex"


def test_resolve_pdf_url_falls_back_to_arxiv_doi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")

    def fake_lookup(doi: str) -> dict:
        _ = doi
        raise LookupError("not in unpaywall")

    def fake_arxiv(doi: str) -> dict:
        assert doi == "10.1234/example"
        return {
            "title": "Example paper",
            "abstract": "arxiv meta",
            "doi": doi,
            "url": "https://arxiv.org/abs/2401.99999",
            "id": "arxiv:2401.99999",
            "source_db": "arxiv",
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr("maya_papers_mcp.fulltext.fetch_arxiv_by_doi", fake_arxiv)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fulltext_fallback_provider_ids",
        lambda: ["openalex", "semantic_scholar", "arxiv"],
    )

    pdf, source, abstract = resolve_pdf_url(doi="10.1234/example")
    assert "arxiv.org/pdf/2401.99999" in pdf
    assert source == "arxiv"
    assert abstract == "arxiv meta"


def test_collect_pdf_url_candidates_gathers_all_database_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")

    def fake_lookup(doi: str) -> dict:
        _ = doi
        return {
            "pdf_url": "https://example.org/unpaywall.pdf",
            "landing_url": "https://example.org/",
            "arxiv_id_hint": None,
            "paper": {"abstract": "uw"},
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_by_doi",
        lambda _doi: {
            "title": "OA",
            "abstract": "oa",
            "doi": "10.1000/oa",
            "url": "https://example.org/openalex.pdf",
            "id": "openalex:W1",
            "source_db": "openalex",
        },
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: {
            "title": "S2",
            "abstract": "s2",
            "doi": "10.1000/oa",
            "url": "https://example.org/semantic.pdf",
            "id": "s2:abc",
            "source_db": "semantic_scholar",
        },
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_arxiv_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fulltext_fallback_provider_ids",
        lambda: ["openalex", "semantic_scholar", "arxiv"],
    )

    candidates = collect_pdf_url_candidates(doi="10.1000/oa")
    urls = [row[0] for row in candidates]
    sources = [row[1] for row in candidates]
    assert "https://example.org/unpaywall.pdf" in urls
    assert "https://example.org/openalex.pdf" in urls
    assert "https://example.org/semantic.pdf" in urls
    assert sources[0] == "unpaywall"


def test_collect_pdf_url_candidates_prefers_openalex_content_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.get_openalex_api_key",
        lambda: "test-key",
    )
    monkeypatch.setattr(
        "maya_papers_mcp.openalex_client.get_openalex_api_key",
        lambda: "test-key",
    )

    def fake_lookup(doi: str) -> dict:
        _ = doi
        return {
            "pdf_url": "https://example.org/unpaywall.pdf",
            "landing_url": "https://example.org/",
            "arxiv_id_hint": None,
            "paper": {"abstract": "uw"},
        }

    def fake_openalex_raw(doi: str) -> dict:
        assert doi == "10.1000/oa"
        return {
            "id": "https://openalex.org/W999",
            "abstract_inverted_index": {"hosted": [0], "pdf": [1]},
            "has_content": {"pdf": True, "grobid_xml": True},
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_work_raw_by_doi",
        fake_openalex_raw,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_arxiv_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fulltext_fallback_provider_ids",
        lambda: ["openalex"],
    )

    candidates = collect_pdf_url_candidates(doi="10.1000/oa")
    assert candidates[0][1] == "openalex_content"
    assert "content.openalex.org/works/W999.pdf" in candidates[0][0]
    assert "api_key=test-key" in candidates[0][0]


def test_fetch_fulltext_falls_back_to_openalex_tei(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.get_openalex_api_key",
        lambda: "test-key",
    )
    monkeypatch.setattr(
        "maya_papers_mcp.openalex_client.get_openalex_api_key",
        lambda: "test-key",
    )

    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.collect_pdf_url_candidates",
        lambda **_kwargs: [
            ("https://example.org/missing.pdf", "unpaywall", "uw abstract"),
        ],
    )

    tei_body = (
        "<TEI><text><body><div><p>"
        + ("This is the full paper body extracted from GROBID TEI XML. " * 8)
        + "</p></div></body></text></TEI>"
    )

    def fake_tei(doi: str) -> tuple[str, str | None]:
        _ = doi
        return tei_body, "tei abstract"

    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_tei_fulltext_by_doi",
        fake_tei,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_europepmc_fulltext_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.download_pdf",
        lambda _url: (_ for _ in ()).throw(ValueError("HTTP 404")),
    )

    result = fetch_fulltext(
        candidate_id="c1",
        doi="10.1000/tei",
        title="TEI Paper",
    )
    assert result["paper"]["source"] == "openalex_tei"
    section_titles = [s["title"] for s in result["paper"]["sections"]]
    assert "Body" in section_titles or any("Page" in t for t in section_titles)


def test_fetch_fulltext_tries_next_database_when_first_download_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNPAYWALL_EMAIL", "test@example.com")

    def fake_lookup(doi: str) -> dict:
        _ = doi
        return {
            "pdf_url": "https://example.org/bad.pdf",
            "landing_url": "https://example.org/",
            "arxiv_id_hint": None,
            "paper": {"abstract": "uw"},
        }

    monkeypatch.setattr("maya_papers_mcp.fulltext.lookup_doi", fake_lookup)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_by_doi",
        lambda _doi: {
            "title": "OA",
            "abstract": "oa",
            "doi": "10.1000/oa",
            "url": "https://example.org/good.pdf",
            "id": "openalex:W1",
            "source_db": "openalex",
        },
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_semantic_scholar_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_arxiv_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fulltext_fallback_provider_ids",
        lambda: ["openalex", "semantic_scholar", "arxiv"],
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_openalex_tei_fulltext_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.fetch_europepmc_fulltext_by_doi",
        lambda _doi: None,
    )
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext._collect_provider_abstract_text",
        lambda _doi: None,
    )

    calls: list[str] = []

    def fake_download(url: str) -> bytes:
        calls.append(url)
        if "bad.pdf" in url:
            raise ValueError("HTTP 404")
        return b"%PDF-1.4\nHello from the open access paper body " * 20

    monkeypatch.setattr("maya_papers_mcp.fulltext.download_pdf", fake_download)
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.extract_page_texts_from_pdf",
        lambda _pdf: [
            "Hello from the open access paper body with enough text to pass.",
        ],
    )

    result = fetch_fulltext(
        candidate_id="c1",
        doi="10.1000/oa",
        title="OA Paper",
    )
    assert calls == [
        "https://example.org/bad.pdf",
        "https://example.org/good.pdf",
    ]
    assert result["paper"]["source"] == "openalex"


def test_abstract_fallback_is_marked_in_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """MAYA recognises abstract-only papers by this suffix (see its tools_schema.md)."""

    module = "maya_papers_mcp.fulltext."
    monkeypatch.setattr(module + "collect_pdf_url_candidates", lambda **_: [])
    monkeypatch.setattr(module + "fetch_openalex_tei_fulltext_by_doi", lambda _doi: None)
    monkeypatch.setattr(module + "fetch_europepmc_fulltext_by_doi", lambda _doi: None)
    monkeypatch.setattr(
        module + "_collect_provider_abstract_text", lambda _doi: ("An abstract.", "openalex")
    )
    result = fetch_fulltext(candidate_id="c", doi="10.1000/x", title="T")
    assert result["paper"]["source"].endswith("_abstract")
