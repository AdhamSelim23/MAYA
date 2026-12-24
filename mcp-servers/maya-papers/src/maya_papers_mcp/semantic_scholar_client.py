"""
Semantic Scholar Graph API client for paper search.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

import httpx

from maya_papers_mcp.config import (
    get_http_timeout_sec,
    get_semantic_scholar_429_cooldown_sec,
    get_semantic_scholar_api_key,
    get_semantic_scholar_max_retries,
)
from maya_papers_mcp.normalize import maya_paper_record, normalize_doi
from maya_papers_mcp.rate_limit import bump_semantic_scholar_cooldown, semantic_scholar_rate_slot
from maya_papers_mcp.safe_http import safe_client
from maya_papers_mcp.settings import provider_config

_SEARCH_FIELDS = "paperId,title,abstract,year,authors,externalIds,url,openAccessPdf"
_REF_FIELDS = (
    "contexts,isInfluential,"
    "citedPaper.title,citedPaper.year,citedPaper.authors,"
    "citedPaper.externalIds,citedPaper.citationCount"
)
_REF_PAGE_SIZE = 100
_OPTIONAL_MAX_WAIT_SEC = 5.0
_REF_MAX_PAGES = 10


def _s2_headers() -> dict[str, str]:
    headers: dict[str, str] = {"Accept": "application/json"}
    api_key = get_semantic_scholar_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    return headers


def get_semantic_scholar_api_base() -> str:
    cfg = provider_config("semantic_scholar")
    url = (cfg.get("api_url") or "").strip()
    if url:
        return url.rstrip("/")
    from maya_papers_mcp.config import get_semantic_scholar_api_url

    return get_semantic_scholar_api_url()


def _retry_after_sec(response: httpx.Response, *, attempt: int) -> float:
    raw = (response.headers.get("Retry-After") or "").strip()
    if raw.isdigit():
        return max(1.0, float(raw))
    return get_semantic_scholar_429_cooldown_sec() * (attempt + 1)


def _fetch_graph_json(
    url: str,
    params: dict[str, str],
    headers: dict[str, str],
    *,
    optional: bool = False,
) -> dict[str, Any]:
    """
    GET a Graph API URL with global rate limit and 429 retries.

    ``optional`` requests are tried once and skipped during a cooldown: waiting out
    retries can take minutes, for a result the caller can do without.
    """

    timeout = get_http_timeout_sec()
    max_attempts = 1 if optional else get_semantic_scholar_max_retries()
    max_wait = _OPTIONAL_MAX_WAIT_SEC if optional else None
    last_exc: BaseException | None = None

    for attempt in range(max_attempts):
        with semantic_scholar_rate_slot(max_wait):
            try:
                with safe_client(timeout=timeout, headers=headers) as client:
                    response = client.get(url, params=params)
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt >= max_attempts - 1:
                    raise
                time.sleep(min(2.0 * (attempt + 1), 10.0))
                continue

        if response.status_code == 429:
            last_exc = httpx.HTTPStatusError(
                "429 Too Many Requests",
                request=response.request,
                response=response,
            )
            wait = _retry_after_sec(response, attempt=attempt)
            bump_semantic_scholar_cooldown(wait)
            if attempt >= max_attempts - 1:
                raise TimeoutError(
                    "Semantic Scholar rate limited (429). "
                    f"Wait at least {int(get_semantic_scholar_429_cooldown_sec())}s and retry."
                ) from last_exc
            time.sleep(wait)
            continue

        if response.status_code == 404:
            return {}

        if response.status_code >= 500 and attempt < max_attempts - 1:
            time.sleep(2.0 * (attempt + 1))
            continue

        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict):
            return payload
        return {}

    if last_exc:
        raise last_exc
    return {}


def search_semantic_scholar(query: str, limit: int) -> list[dict[str, Any]]:
    """Search Semantic Scholar and return Maya paper dicts."""

    if limit < 1:
        return []

    base = get_semantic_scholar_api_base()
    params = {
        "query": query.strip(),
        "limit": str(min(limit, 100)),
        "fields": _SEARCH_FIELDS,
    }
    payload = _fetch_graph_json(f"{base}/paper/search", params, _s2_headers())

    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []

    results: list[dict[str, Any]] = []
    for row in rows:
        record = _parse_paper_row(row)
        if record:
            results.append(record)
        if len(results) >= limit:
            break
    return results


def fetch_semantic_scholar_by_doi(doi: str) -> dict[str, Any] | None:
    """Fetch one Semantic Scholar paper by DOI (for full-text PDF fallback)."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None

    base = get_semantic_scholar_api_base()
    path_id = quote(f"DOI:{normalized}", safe="")
    params = {"fields": _SEARCH_FIELDS}
    payload = _fetch_graph_json(f"{base}/paper/{path_id}", params, _s2_headers(), optional=True)
    if not payload:
        return None
    return _parse_paper_row(payload)


def fetch_paper_references(
    paper_id: str,
    *,
    limit: int,
    max_pages: int | None = None,
) -> list[dict[str, Any]]:
    """
    Return parsed reference metadata for a paper (``DOI:…`` / ``ARXIV:…`` id).

    Fetches up to ``max_pages`` pages of bibliography entries (default
    ``_REF_MAX_PAGES``). Each ref includes ``in_paper_citation_count`` and
    ``is_influential`` from the reference edge. Ranking is done by the caller.

    ``limit`` is accepted for API compatibility but does not truncate results.
    """

    if limit < 1 or not paper_id.strip():
        return []

    page_cap = _REF_MAX_PAGES if max_pages is None else max(1, min(max_pages, _REF_MAX_PAGES))

    base = get_semantic_scholar_api_base()
    path_id = quote(paper_id.strip(), safe="")
    parsed: list[dict[str, Any]] = []
    bib_order = 0

    for page in range(page_cap):
        params = {
            "fields": _REF_FIELDS,
            "limit": str(_REF_PAGE_SIZE),
            "offset": str(page * _REF_PAGE_SIZE),
        }
        payload = _fetch_graph_json(
            f"{base}/paper/{path_id}/references",
            params,
            _s2_headers(),
        )
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not rows:
            break

        for item in rows:
            if not isinstance(item, dict):
                bib_order += 1
                continue
            ref = _parse_reference_edge(item, bib_order)
            bib_order += 1
            if ref:
                parsed.append(ref)

        if len(rows) < _REF_PAGE_SIZE:
            break

    return parsed


def _parse_reference_edge(item: dict[str, Any], bib_order: int) -> dict[str, Any] | None:
    cited = item.get("citedPaper")
    if not isinstance(cited, dict):
        return None

    contexts = item.get("contexts")
    if not isinstance(contexts, list):
        contexts = []

    ref = _parse_reference_row(cited)
    if not ref:
        return None

    ref["in_paper_citation_count"] = len(contexts)
    ref["is_influential"] = bool(item.get("isInfluential"))
    ref["_bib_order"] = bib_order
    return ref


def _parse_reference_row(row: dict[str, Any]) -> dict[str, Any] | None:
    title = str(row.get("title") or "").strip()
    if not title:
        return None

    year_raw = row.get("year")
    year: int | None = None
    if isinstance(year_raw, int):
        year = year_raw
    elif isinstance(year_raw, str) and year_raw.isdigit():
        year = int(year_raw)

    authors: list[str] = []
    for author in row.get("authors") or []:
        if isinstance(author, dict) and author.get("name"):
            authors.append(str(author["name"]).strip())

    doi: str | None = None
    ext = row.get("externalIds")
    if isinstance(ext, dict):
        raw_doi = ext.get("DOI")
        if raw_doi:
            doi = str(raw_doi).strip()

    citation_count = row.get("citationCount")
    if not isinstance(citation_count, int):
        citation_count = 0

    return {
        "title": title,
        "year": year,
        "authors": authors,
        "doi": doi,
        "citation_count": citation_count,
    }


def _parse_paper_row(row: dict[str, Any]) -> dict[str, Any] | None:
    title = str(row.get("title") or "").strip()
    if not title:
        return None

    paper_id = str(row.get("paperId") or "").strip()
    external = row.get("externalIds") if isinstance(row.get("externalIds"), dict) else {}
    doi = external.get("DOI") if isinstance(external, dict) else None

    authors_raw = row.get("authors") or []
    authors: list[str] = []
    if isinstance(authors_raw, list):
        for author in authors_raw:
            if isinstance(author, dict) and author.get("name"):
                authors.append(str(author["name"]).strip())

    url = str(row.get("url") or "").strip() or None
    oa = row.get("openAccessPdf")
    if isinstance(oa, dict) and oa.get("url"):
        url = str(oa["url"]).strip()

    year_raw = row.get("year")
    year: int | None = None
    if isinstance(year_raw, int):
        year = year_raw
    elif isinstance(year_raw, str) and year_raw.isdigit():
        year = int(year_raw)

    return maya_paper_record(
        title=title,
        abstract=str(row.get("abstract") or "").strip(),
        doi=str(doi).strip() if doi else None,
        year=year,
        authors=authors,
        url=url,
        record_id=f"s2:{paper_id}" if paper_id else None,
        source_db="semantic_scholar",
    )
