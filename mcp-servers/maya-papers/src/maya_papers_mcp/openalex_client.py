"""
OpenAlex API client for paper search.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlunparse

from maya_papers_mcp.config import get_http_timeout_sec, get_openalex_api_key, get_openalex_mailto
from maya_papers_mcp.normalize import maya_paper_record, normalize_doi
from maya_papers_mcp.safe_http import safe_client
from maya_papers_mcp.settings import provider_config

OPENALEX_CONTENT_BASE = "https://content.openalex.org"


def get_openalex_api_base() -> str:
    cfg = provider_config("openalex")
    url = (cfg.get("api_url") or "").strip()
    if url:
        return url.rstrip("/")
    from maya_papers_mcp.config import get_openalex_api_url

    return get_openalex_api_url()


def reconstruct_openalex_abstract(work: dict[str, Any]) -> str:
    """Rebuild abstract plain text from an OpenAlex work object."""

    inverted = work.get("abstract_inverted_index")
    if not isinstance(inverted, dict):
        return ""
    return _reconstruct_abstract(inverted)


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            if isinstance(pos, int):
                positions.append((pos, word))
    if not positions:
        return ""
    positions.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positions)


def search_openalex(query: str, limit: int) -> list[dict[str, Any]]:
    """Search OpenAlex works and return Maya paper dicts."""

    if limit < 1:
        return []

    base = get_openalex_api_base()
    params: dict[str, str] = {
        "search": query.strip(),
        "per-page": str(min(limit, 200)),
    }
    mailto = get_openalex_mailto()
    if mailto:
        params["mailto"] = mailto
    api_key = get_openalex_api_key()
    if api_key:
        params["api_key"] = api_key

    timeout = get_http_timeout_sec()
    last_exc: BaseException | None = None
    for attempt in range(2):
        try:
            with safe_client(timeout=timeout, headers={"Accept": "application/json"}) as client:
                response = client.get(f"{base}/works", params=params)
            if response.status_code == 401:
                raise ValueError(
                    "OpenAlex rejected the API key (401 Unauthorized). "
                    "In MCP databases, paste only your key string — not a curl command or URL."
                ) from None
            if response.status_code == 429 and attempt == 0:
                time.sleep(3.0)
                continue
            response.raise_for_status()
            payload = response.json()
            break
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(1.0)
                continue
            raise
    else:
        if last_exc:
            raise last_exc
        return []

    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []

    results: list[dict[str, Any]] = []
    for row in rows:
        record = _parse_work_row(row)
        if record:
            results.append(record)
        if len(results) >= limit:
            break
    return results


def openalex_short_work_id(work: dict[str, Any]) -> str | None:
    openalex_id = str(work.get("id") or "").strip()
    if not openalex_id:
        return None
    short_id = openalex_id.rsplit("/", 1)[-1]
    return short_id if short_id.upper().startswith("W") else None


def append_openalex_api_key(url: str) -> str:
    """Attach ``api_key`` query param for content.openalex.org downloads."""

    key = get_openalex_api_key()
    if not key or "api_key=" in url.lower():
        return url
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query["api_key"] = [key]
    new_query = urlencode([(k, v[0]) for k, v in query.items()])
    return urlunparse(parsed._replace(query=new_query))


def openalex_content_pdf_url(work_id: str) -> str:
    short_id = work_id.strip()
    if short_id.upper().startswith("HTTPS://OPENALEX.ORG/"):
        short_id = short_id.rsplit("/", 1)[-1]
    return append_openalex_api_key(f"{OPENALEX_CONTENT_BASE}/works/{short_id}.pdf")


def openalex_content_tei_url(work_id: str) -> str:
    short_id = work_id.strip()
    if short_id.upper().startswith("HTTPS://OPENALEX.ORG/"):
        short_id = short_id.rsplit("/", 1)[-1]
    return append_openalex_api_key(f"{OPENALEX_CONTENT_BASE}/works/{short_id}.grobid-xml")


def openalex_content_pdf_candidates_from_work(
    work: dict[str, Any],
) -> list[tuple[str, str]]:
    """
    Return ``(url, format)`` pairs for OpenAlex hosted full text.

    Prefers explicit ``content_urls`` from the work object, then ``has_content`` flags.
    """

    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(url: str | None, fmt: str) -> None:
        if not url or not str(url).strip():
            return
        full = append_openalex_api_key(str(url).strip())
        if full.lower() in seen:
            return
        seen.add(full.lower())
        candidates.append((full, fmt))

    content_urls = work.get("content_urls")
    if isinstance(content_urls, dict):
        add(content_urls.get("pdf"), "pdf")
        add(content_urls.get("grobid_xml"), "tei_xml")
        add(content_urls.get("grobid-xml"), "tei_xml")

    short_id = openalex_short_work_id(work)
    has_content = work.get("has_content")
    if short_id and isinstance(has_content, dict):
        if has_content.get("pdf"):
            add(openalex_content_pdf_url(short_id), "pdf")
        if has_content.get("grobid_xml"):
            add(openalex_content_tei_url(short_id), "tei_xml")

    return candidates


def fetch_openalex_work_raw_by_doi(doi: str) -> dict[str, Any] | None:
    """Fetch raw OpenAlex work JSON by DOI."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None

    base = get_openalex_api_base()
    params: dict[str, str] = {}
    mailto = get_openalex_mailto()
    if mailto:
        params["mailto"] = mailto
    api_key = get_openalex_api_key()
    if api_key:
        params["api_key"] = api_key

    work_ref = quote(f"https://doi.org/{normalized}", safe="")
    timeout = get_http_timeout_sec()
    with safe_client(timeout=timeout, headers={"Accept": "application/json"}) as client:
        response = client.get(f"{base}/works/{work_ref}", params=params or None)
        if response.status_code == 404:
            return None
        if response.status_code == 401:
            raise ValueError(
                "OpenAlex rejected the API key (401 Unauthorized). "
                "In MCP databases, paste only your key string — not a curl command or URL."
            )
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, dict):
        return None
    return payload


def fetch_openalex_by_doi(doi: str) -> dict[str, Any] | None:
    """Fetch one OpenAlex work by DOI (for full-text PDF fallback)."""

    payload = fetch_openalex_work_raw_by_doi(doi)
    if not payload:
        return None
    return _parse_work_row(payload)


def _parse_work_row(row: dict[str, Any]) -> dict[str, Any] | None:
    title = str(row.get("title") or row.get("display_name") or "").strip()
    if not title:
        return None

    openalex_id = str(row.get("id") or "").strip()
    short_id = openalex_id.rsplit("/", 1)[-1] if openalex_id else ""

    doi_raw = row.get("doi")
    doi = normalize_doi(str(doi_raw).strip() if doi_raw else None)

    year_raw = row.get("publication_year")
    year: int | None = None
    if isinstance(year_raw, int):
        year = year_raw
    elif isinstance(year_raw, str) and year_raw.isdigit():
        year = int(year_raw)

    authors: list[str] = []
    authorships = row.get("authorships")
    if isinstance(authorships, list):
        for authorship in authorships:
            if not isinstance(authorship, dict):
                continue
            author = authorship.get("author")
            if isinstance(author, dict) and author.get("display_name"):
                authors.append(str(author["display_name"]).strip())

    abstract = _reconstruct_abstract(row.get("abstract_inverted_index"))

    pdf_url: str | None = None
    landing_url: str | None = None
    primary = row.get("primary_location")
    if isinstance(primary, dict):
        pdf_raw = primary.get("pdf_url")
        if pdf_raw:
            pdf_url = str(pdf_raw).strip() or None
        land_raw = primary.get("landing_page_url")
        if land_raw:
            landing_url = str(land_raw).strip() or None

    best_oa = row.get("best_oa_location")
    if isinstance(best_oa, dict) and not pdf_url:
        best_pdf = best_oa.get("pdf_url")
        if best_pdf:
            pdf_url = str(best_pdf).strip() or None
        if not landing_url and best_oa.get("landing_page_url"):
            landing_url = str(best_oa["landing_page_url"]).strip() or None

    open_access = row.get("open_access")
    if isinstance(open_access, dict):
        oa_url = (open_access.get("oa_url") or "").strip()
        if oa_url:
            lower = oa_url.lower()
            if lower.endswith(".pdf") or "arxiv.org/pdf/" in lower:
                pdf_url = pdf_url or oa_url
            elif not landing_url:
                landing_url = oa_url

    url = pdf_url or landing_url
    if not url and doi:
        url = f"https://doi.org/{doi}"

    return maya_paper_record(
        title=title,
        abstract=abstract,
        doi=doi,
        year=year,
        authors=authors,
        url=url,
        record_id=f"openalex:{short_id}" if short_id else None,
        source_db="openalex",
    )
