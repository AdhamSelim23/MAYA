"""
Resolve and extract full paper text (Unpaywall OA PDF, arXiv PDF, database fallbacks).
"""

from __future__ import annotations

import re
from typing import Any

from maya_papers_mcp.arxiv_client import fetch_arxiv_by_doi, fetch_arxiv_by_id
from maya_papers_mcp.config import (
    get_fulltext_body_max_chars,
    get_http_timeout_sec,
    get_openalex_api_key,
    get_pdf_max_bytes,
    get_user_agent,
)
from maya_papers_mcp.normalize import (
    arxiv_id_from_datacite_doi,
    arxiv_pdf_url,
    make_sections_from_pdf_pages,
    make_sections_from_text,
    maya_fulltext_paper,
    normalize_doi,
    parse_arxiv_id_from_record_id,
    parse_arxiv_id_from_url,
)
from maya_papers_mcp.openalex_client import (
    fetch_openalex_by_doi,
    fetch_openalex_work_raw_by_doi,
    openalex_content_pdf_candidates_from_work,
    openalex_content_tei_url,
    openalex_short_work_id,
    reconstruct_openalex_abstract,
)
from maya_papers_mcp.safe_http import describe_error, safe_client, safe_download
from maya_papers_mcp.semantic_scholar_client import fetch_semantic_scholar_by_doi
from maya_papers_mcp.settings import fulltext_fallback_provider_ids
from maya_papers_mcp.unpaywall_client import lookup_doi

_HTML_URL_RE = re.compile(r"\.html?$", re.IGNORECASE)
_MIN_ALTERNATE_BODY_CHARS = 200


class PdfLimitError(ValueError):
    """The PDF is larger than the caller allows."""


def _url_path_lower(url: str) -> str:
    return url.split("?", 1)[0].lower()


def _is_usable_pdf_url(url: str | None) -> bool:
    if not url or _HTML_URL_RE.search(url):
        return False
    lower = url.lower()
    path_lower = _url_path_lower(url)
    return (
        path_lower.endswith(".pdf")
        or "content.openalex.org" in lower
        or "arxiv.org/pdf/" in lower
        or "/pdf" in lower
    )


def _result_from_maya_paper(record: dict[str, Any]) -> tuple[str, str, str | None] | None:
    """Extract a PDF URL from a normalized Maya paper record."""

    abstract = (record.get("abstract") or "").strip() or None
    source = str(record.get("source_db") or "mcp")
    url = (record.get("url") or "").strip()

    if _is_usable_pdf_url(url):
        if "arxiv.org" in url.lower():
            return url, "arxiv", abstract
        return url, source, abstract

    record_id = record.get("id") or record.get("record_id")
    arxiv_id = parse_arxiv_id_from_record_id(record_id) or parse_arxiv_id_from_url(url)
    if arxiv_id:
        return arxiv_pdf_url(arxiv_id), "arxiv", abstract

    return None


def _fetch_provider_record(provider_id: str, doi: str) -> dict[str, Any] | None:
    if provider_id == "openalex":
        return fetch_openalex_by_doi(doi)
    if provider_id == "semantic_scholar":
        return fetch_semantic_scholar_by_doi(doi)
    if provider_id == "arxiv":
        return fetch_arxiv_by_doi(doi)
    return None


def _append_pdf_candidate(
    candidates: list[tuple[str, str, str | None]],
    seen_urls: set[str],
    pdf_url: str | None,
    source: str,
    abstract: str | None = None,
) -> None:
    if not pdf_url or not _is_usable_pdf_url(pdf_url):
        return
    normalized = _url_path_lower(pdf_url.strip()).rstrip("/")
    if normalized in seen_urls:
        return
    seen_urls.add(normalized)
    candidates.append((pdf_url.strip(), source, abstract))


def _collect_database_provider_candidates(
    doi: str,
    candidates: list[tuple[str, str, str | None]],
    seen_urls: set[str],
) -> None:
    """
    Add PDF URL candidates from every configured literature database.

    Independent of which source was used for Team 1 search.
    """

    normalized = normalize_doi(doi)
    if not normalized:
        return

    for provider_id in fulltext_fallback_provider_ids():
        try:
            record = _fetch_provider_record(provider_id, normalized)
            if not record:
                continue
            resolved = _result_from_maya_paper(record)
            if not resolved:
                continue
            pdf_url, source, abstract = resolved
            label = provider_id if source == "mcp" else source
            _append_pdf_candidate(candidates, seen_urls, pdf_url, label, abstract)
        except Exception:
            continue


def _collect_openalex_content_pdf_candidates(
    doi: str,
    candidates: list[tuple[str, str, str | None]],
    seen_urls: set[str],
) -> str | None:
    """Add OpenAlex hosted PDF URLs (``content.openalex.org``) when available."""

    if not get_openalex_api_key():
        return None

    try:
        work = fetch_openalex_work_raw_by_doi(doi)
    except Exception:
        return None

    if not work:
        return None

    abstract = reconstruct_openalex_abstract(work) or None
    for url, fmt in openalex_content_pdf_candidates_from_work(work):
        if fmt != "pdf":
            continue
        _append_pdf_candidate(candidates, seen_urls, url, "openalex_content", abstract)
    return abstract


def collect_pdf_url_candidates(
    *,
    doi: str | None = None,
    url: str | None = None,
    title: str | None = None,
) -> list[tuple[str, str, str | None]]:
    """
    Collect ordered PDF URL candidates from all resolution paths.

    Returns deduplicated ``(pdf_url, source, abstract_hint)`` tuples.
    """

    _ = title
    candidates: list[tuple[str, str, str | None]] = []
    seen_urls: set[str] = set()

    arxiv_id = parse_arxiv_id_from_url(url)
    if not arxiv_id and url and "arxiv" in url.lower():
        arxiv_id = url.rsplit("/", 1)[-1].replace(".pdf", "")

    arxiv_from_doi = arxiv_id_from_datacite_doi(normalize_doi(doi))
    if arxiv_from_doi:
        meta = fetch_arxiv_by_id(arxiv_from_doi)
        abstract = (meta or {}).get("abstract") if meta else None
        _append_pdf_candidate(
            candidates,
            seen_urls,
            arxiv_pdf_url(arxiv_from_doi),
            "arxiv",
            abstract,
        )

    if doi:
        _collect_openalex_content_pdf_candidates(doi, candidates, seen_urls)

        try:
            uw = lookup_doi(doi)
            abstract = (uw.get("paper") or {}).get("abstract") or ""
            _append_pdf_candidate(
                candidates,
                seen_urls,
                uw.get("pdf_url"),
                "unpaywall",
                abstract or None,
            )
            hint = uw.get("arxiv_id_hint")
            if hint:
                _append_pdf_candidate(
                    candidates,
                    seen_urls,
                    arxiv_pdf_url(hint),
                    "arxiv",
                    abstract or None,
                )
        except Exception:
            # Unpaywall being down or unconfigured must not hide other sources.
            pass

        _collect_database_provider_candidates(doi, candidates, seen_urls)

    if arxiv_id:
        meta = fetch_arxiv_by_id(arxiv_id)
        abstract = (meta or {}).get("abstract") if meta else None
        _append_pdf_candidate(
            candidates,
            seen_urls,
            arxiv_pdf_url(arxiv_id),
            "arxiv",
            abstract,
        )

    if url and url.lower().endswith(".pdf"):
        _append_pdf_candidate(candidates, seen_urls, url, "direct", None)

    if url and "arxiv.org/pdf/" in url.lower():
        _append_pdf_candidate(candidates, seen_urls, url, "arxiv", None)

    return candidates


def resolve_pdf_url(
    *,
    doi: str | None = None,
    url: str | None = None,
    title: str | None = None,
) -> tuple[str, str, str | None]:
    """
    Pick the first PDF URL candidate.

    See ``collect_pdf_url_candidates`` for the full multi-database list.
    """

    candidates = collect_pdf_url_candidates(doi=doi, url=url, title=title)
    if not candidates:
        raise LookupError(
            "could not resolve open-access PDF URL "
            "(tried Unpaywall and configured literature databases)"
        )
    return candidates[0]


def download_bytes(url: str) -> bytes:
    """Download raw bytes with size cap."""

    return safe_download(
        url,
        max_bytes=get_pdf_max_bytes(),
        timeout=get_http_timeout_sec(),
        user_agent=get_user_agent(),
    ).data


def download_pdf(url: str) -> bytes:
    """Download PDF bytes with size cap."""

    data = download_bytes(url)
    if not data.startswith(b"%PDF"):
        raise ValueError(f"URL did not return PDF bytes (got {len(data)} bytes)")
    return data


def tei_xml_to_plain_text(xml_bytes: bytes) -> str:
    """Extract readable text from TEI / GROBID XML."""

    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        text = re.sub(
            r"<[^>]+>",
            " ",
            xml_bytes.decode("utf-8", errors="replace"),
        )
        return re.sub(r"\s+", " ", text).strip()

    parts: list[str] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag not in ("p", "div", "head", "title", "abstract", "body"):
            continue
        chunk = " ".join(elem.itertext()).strip()
        if chunk:
            parts.append(chunk)
    if not parts:
        parts = [" ".join(root.itertext()).strip()]
    return "\n\n".join(parts).strip()


def _xml_to_plain_text(xml_bytes: bytes) -> str:
    """Extract plain text from JATS / generic scholarly XML."""

    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return tei_xml_to_plain_text(xml_bytes)

    parts: list[str] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag in ("p", "sec", "abstract", "body", "title"):
            chunk = " ".join(elem.itertext()).strip()
            if chunk:
                parts.append(chunk)
    if not parts:
        return tei_xml_to_plain_text(xml_bytes)
    return "\n\n".join(parts).strip()


def fetch_europepmc_fulltext_by_doi(doi: str) -> tuple[str, str | None] | None:
    """Fetch Europe PMC full-text XML by DOI when the paper is in PMC."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None

    base = "https://www.ebi.ac.uk/europepmc/webservices/rest"
    timeout = get_http_timeout_sec()
    headers = {"User-Agent": get_user_agent(), "Accept": "application/json"}
    try:
        with safe_client(timeout=timeout, headers=headers, follow_redirects=True) as client:
            search = client.get(
                f"{base}/search",
                params={"query": f"DOI:{normalized}", "format": "json", "pageSize": 1},
            )
            search.raise_for_status()
            payload = search.json()
            results = (payload.get("resultList") or {}).get("result") or []
            if not results:
                return None
            hit = results[0]
            pmcid = (hit.get("pmcid") or "").strip()
            if not pmcid:
                return None
            xml_response = client.get(f"{base}/{pmcid}/fullTextXML")
            if xml_response.status_code == 404:
                return None
            xml_response.raise_for_status()
            body = _xml_to_plain_text(xml_response.content)
            abstract = (hit.get("abstractText") or "").strip() or None
    except Exception:
        return None

    if len(body.strip()) < _MIN_ALTERNATE_BODY_CHARS:
        return None
    return body, abstract


def fetch_openalex_tei_fulltext_by_doi(doi: str) -> tuple[str, str | None] | None:
    """Download GROBID TEI XML from OpenAlex content API."""

    if not get_openalex_api_key():
        return None

    try:
        work = fetch_openalex_work_raw_by_doi(doi)
    except Exception:
        return None

    if not work:
        return None

    abstract = reconstruct_openalex_abstract(work) or None
    tei_url: str | None = None
    for url, fmt in openalex_content_pdf_candidates_from_work(work):
        if fmt == "tei_xml":
            tei_url = url
            break
    if not tei_url:
        short_id = openalex_short_work_id(work)
        has_content = work.get("has_content")
        if short_id and isinstance(has_content, dict) and has_content.get("grobid_xml"):
            tei_url = openalex_content_tei_url(short_id)

    if not tei_url:
        return None

    try:
        xml_bytes = download_bytes(tei_url)
        body = tei_xml_to_plain_text(xml_bytes)
    except Exception:
        return None

    if len(body.strip()) < _MIN_ALTERNATE_BODY_CHARS:
        return None
    return body, abstract


def _collect_provider_abstract_text(doi: str) -> tuple[str, str] | None:
    """Merge abstracts from configured providers as a last-resort text source."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None

    chunks: list[str] = []
    sources: list[str] = []

    try:
        work = fetch_openalex_work_raw_by_doi(normalized)
        if work:
            abstract = reconstruct_openalex_abstract(work).strip()
            if abstract:
                chunks.append(abstract)
                sources.append("openalex")
    except Exception:
        pass

    for provider_id in fulltext_fallback_provider_ids():
        if provider_id == "openalex":
            continue
        try:
            record = _fetch_provider_record(provider_id, normalized)
            if not record:
                continue
            abstract = (record.get("abstract") or "").strip()
            if abstract and abstract not in chunks:
                chunks.append(abstract)
                sources.append(provider_id)
        except Exception:
            continue

    try:
        uw = lookup_doi(normalized)
        abstract = ((uw.get("paper") or {}).get("abstract") or "").strip()
        if abstract and abstract not in chunks:
            chunks.append(abstract)
            sources.append("unpaywall")
    except Exception:
        pass

    if not chunks:
        return None
    return "\n\n".join(chunks), "+".join(sources)


def _fetch_alternate_fulltext(
    *,
    doi: str | None,
    title: str | None,
    abstract_hint: str | None,
) -> tuple[str, str, str | None] | None:
    """
    Try non-PDF full-text sources (TEI XML, Europe PMC, provider abstracts).

    Returns ``(body, source, abstract)`` or None.
    """

    normalized = normalize_doi(doi)
    if not normalized:
        return None

    attempts: list[tuple[str, str, Any]] = [
        ("openalex_tei", "tei_xml", fetch_openalex_tei_fulltext_by_doi),
        ("europepmc", "jats_xml", fetch_europepmc_fulltext_by_doi),
    ]

    errors: list[str] = []
    for source, fmt, fetcher in attempts:
        try:
            result = fetcher(normalized)
            if not result:
                errors.append(f"{source}: no {fmt} content")
                continue
            body, abstract = result
            if body.strip():
                return body.strip(), source, abstract or abstract_hint
        except Exception as exc:
            errors.append(f"{source}: {describe_error(exc)}")
            continue

    merged = _collect_provider_abstract_text(normalized)
    if merged:
        body, source = merged
        if body.strip():
            return body.strip(), f"{source}_abstract", abstract_hint

    return None


def _build_fulltext_from_body(
    *,
    body: str,
    source: str,
    title: str | None,
    abstract_hint: str | None,
    max_section_chars: int | None,
) -> dict[str, Any]:
    display_title = (title or "").strip() or "Full text"
    body_cap = max_section_chars if max_section_chars is not None else get_fulltext_body_max_chars()
    sections = make_sections_from_text(
        body,
        abstract=abstract_hint,
        max_chars=body_cap,
    )
    if not sections:
        raise ValueError("no sections produced from alternate full text")
    return maya_fulltext_paper(
        title=display_title,
        sections=sections,
        source=source,
    )


def extract_page_texts_from_pdf(
    pdf_bytes: bytes,
    *,
    max_pages: int | None = None,
    max_chars: int | None = None,
) -> list[str]:
    """
    Extract plain text per PDF page using PyMuPDF.

    ``max_pages`` / ``max_chars`` raise ``PdfLimitError`` instead of truncating, so
    a caller never analyzes part of a document without knowing.
    """

    import fitz  # pymupdf

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if max_pages is not None and doc.page_count > max_pages:
            raise PdfLimitError(f"PDF has more than {max_pages} pages")
        texts: list[str] = []
        total = 0
        for page in doc:
            text = page.get_text("text")
            total += len(text)
            if max_chars is not None and total > max_chars:
                raise PdfLimitError(f"PDF contains more than {max_chars} characters of text")
            texts.append(text)
        return texts
    finally:
        doc.close()


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract plain text from PDF using PyMuPDF."""

    return "\n\n".join(extract_page_texts_from_pdf(pdf_bytes)).strip()


def fetch_fulltext(
    *,
    candidate_id: str,
    doi: str | None = None,
    url: str | None = None,
    title: str | None = None,
    max_section_chars: int | None = None,
) -> dict[str, Any]:
    """
    Build Maya ``get_paper_fulltext`` response dict.

    Raises:
        LookupError, ValueError, httpx.HTTPError on failure.
    """

    _ = candidate_id
    arxiv_id = parse_arxiv_id_from_url(url)
    if not arxiv_id and url and re.match(r"^\d{4}\.\d{4,5}", url.strip()):
        arxiv_id = url.strip().split("v")[0]

    candidates = collect_pdf_url_candidates(doi=doi, url=url, title=title)
    errors: list[str] = []
    abstract_hint: str | None = None

    for pdf_url, source, abstract_hint in candidates:
        try:
            if not abstract_hint and arxiv_id:
                meta = fetch_arxiv_by_id(arxiv_id)
                if meta:
                    abstract_hint = meta.get("abstract")

            pdf_bytes = download_pdf(pdf_url)
            page_texts = extract_page_texts_from_pdf(pdf_bytes)
            body = "\n\n".join(page_texts).strip()
            if not body.strip():
                errors.append(f"{source}: PDF contained no extractable text")
                continue

            display_title = (title or "").strip() or "Full text"
            body_cap = (
                max_section_chars
                if max_section_chars is not None
                else get_fulltext_body_max_chars()
            )
            sections = make_sections_from_pdf_pages(
                page_texts,
                abstract=abstract_hint,
                max_chars=body_cap,
            )
            if not any(s.get("section_id", "").startswith("sec_p") for s in sections):
                sections = make_sections_from_text(
                    body,
                    abstract=abstract_hint,
                    max_chars=body_cap,
                )
            if not sections:
                errors.append(f"{source}: no sections produced from PDF")
                continue

            return maya_fulltext_paper(
                title=display_title,
                sections=sections,
                source=source,
            )
        except Exception as exc:
            errors.append(f"{source}: {describe_error(exc)}")
            continue

    if doi:
        try:
            alt = _fetch_alternate_fulltext(
                doi=doi,
                title=title,
                abstract_hint=abstract_hint,
            )
            if alt:
                body, alt_source, alt_abstract = alt
                return _build_fulltext_from_body(
                    body=body,
                    source=alt_source,
                    title=title,
                    abstract_hint=alt_abstract,
                    max_section_chars=max_section_chars,
                )
        except Exception as exc:
            errors.append(f"alternate: {describe_error(exc)}")

    if not candidates and not errors:
        raise LookupError(
            "could not resolve open-access PDF URL "
            "(tried OpenAlex content, Unpaywall, and configured literature databases)"
        )

    raise LookupError(
        "could not fetch full text from any configured source; "
        + "; ".join(errors[:8])
        + ("; …" if len(errors) > 8 else "")
    )
