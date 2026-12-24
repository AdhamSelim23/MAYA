"""
arXiv Atom API client for literature search and metadata.
"""

from __future__ import annotations

import re
import time
from typing import Any
from xml.etree import ElementTree as ET

import httpx

from maya_papers_mcp.config import (
    get_arxiv_429_cooldown_sec,
    get_arxiv_api_url,
    get_arxiv_max_fetch_sec,
    get_arxiv_max_retries,
    get_http_timeout_sec,
    get_user_agent,
)
from maya_papers_mcp.normalize import (
    arxiv_abs_url,
    maya_paper_record,
    normalize_doi,
    parse_arxiv_id_from_url,
)
from maya_papers_mcp.query_keywords import compose_arxiv_search_query, extract_search_keywords
from maya_papers_mcp.rate_limit import arxiv_rate_slot, bump_arxiv_cooldown, wait_for_arxiv
from maya_papers_mcp.safe_http import describe_error, safe_client


def _arxiv_api_url() -> str:
    return get_arxiv_api_url()


ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

# arXiv API: at most this many results per HTTP request (paginate for larger limits).
ARXIV_SEARCH_BATCH_SIZE = 10


def build_arxiv_search_query(user_query: str) -> str:
    """
    Map natural language query to arXiv ``search_query``.

    Keywords are joined with spaced `` AND `` / `` OR `` (not ``+AND+``, which
    arXiv treats incorrectly and always returns zero results).
    """

    q = (user_query or "").strip()
    if not q:
        raise ValueError("query must not be empty")

    if q.lower().startswith("arxiv:"):
        aid = q.split(":", 1)[1].strip()
        return f"id_list={aid}"

    if re.match(r"^\d{4}\.\d{4,5}(?:v\d+)?$", q):
        return f"id_list={q}"

    terms = extract_search_keywords(q, max_terms=6)
    if not terms:
        terms = ["research"]
    return compose_arxiv_search_query(terms)


def _parse_entry(entry: ET.Element) -> dict[str, Any] | None:
    title_el = entry.find("atom:title", ATOM_NS)
    if title_el is None or not (title_el.text or "").strip():
        return None

    title = " ".join((title_el.text or "").split())

    summary_el = entry.find("atom:summary", ATOM_NS)
    abstract = " ".join((summary_el.text or "").split()) if summary_el is not None else ""

    authors: list[str] = []
    for author in entry.findall("atom:author", ATOM_NS):
        name_el = author.find("atom:name", ATOM_NS)
        if name_el is not None and (name_el.text or "").strip():
            authors.append(name_el.text.strip())

    published_el = entry.find("atom:published", ATOM_NS)
    year: int | None = None
    if published_el is not None and published_el.text:
        try:
            year = int(published_el.text[:4])
        except ValueError:
            year = None

    id_el = entry.find("atom:id", ATOM_NS)
    abs_url = (id_el.text or "").strip() if id_el is not None else ""
    arxiv_id = parse_arxiv_id_from_url(abs_url)
    if not arxiv_id and abs_url:
        arxiv_id = abs_url.rsplit("/", 1)[-1]

    doi_el = entry.find("arxiv:doi", ATOM_NS)
    doi = normalize_doi(doi_el.text if doi_el is not None else None)

    record_id = f"arxiv:{arxiv_id}" if arxiv_id else None
    url = arxiv_abs_url(arxiv_id) if arxiv_id else abs_url or None

    return maya_paper_record(
        title=title,
        abstract=abstract,
        doi=doi,
        year=year,
        authors=authors,
        url=url,
        record_id=record_id,
        source_db="arxiv",
    )


def _fetch_atom_xml(params: dict[str, str]) -> str:
    """Fetch Atom XML with global rate limit, bounded total wait, and few retries."""

    headers = {"User-Agent": get_user_agent()}
    timeout = get_http_timeout_sec()
    deadline = time.monotonic() + get_arxiv_max_fetch_sec()
    max_attempts = get_arxiv_max_retries()
    last_exc: BaseException | None = None
    saw_429 = False

    for attempt in range(max_attempts):
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"arXiv fetch exceeded {get_arxiv_max_fetch_sec():.0f}s budget "
                f"(last error: {describe_error(last_exc) if last_exc else 'none'})"
            )
        with arxiv_rate_slot():
            try:
                with safe_client(timeout=timeout, headers=headers) as client:
                    response = client.get(_arxiv_api_url(), params=params)
            except (httpx.TimeoutException, httpx.ReadTimeout, httpx.ConnectError) as exc:
                last_exc = exc
                if attempt < max_attempts - 1 and time.monotonic() < deadline:
                    time.sleep(min(4.0, deadline - time.monotonic()))
                    continue
                raise

        if response.status_code == 429:
            saw_429 = True
            last_exc = httpx.HTTPStatusError(
                "429 Too Many Requests",
                request=response.request,
                response=response,
            )
            if attempt >= max_attempts - 1:
                raise TimeoutError(
                    "arXiv rate limited (429 Too Many Requests). "
                    f"Wait at least {int(get_arxiv_429_cooldown_sec())}s before retrying; "
                    "requests are batched at 10 papers with a global min interval between calls."
                ) from last_exc
            cooldown = min(
                get_arxiv_429_cooldown_sec() * (attempt + 1),
                max(20.0, get_arxiv_max_fetch_sec() / 3),
            )
            bump_arxiv_cooldown(cooldown)
            remaining = deadline - time.monotonic()
            if remaining <= 0 or (saw_429 and attempt >= 1):
                raise TimeoutError(
                    f"arXiv rate limited (429) and time budget exhausted "
                    f"({get_arxiv_max_fetch_sec():.0f}s). Wait ~{int(get_arxiv_429_cooldown_sec())}s "
                    "and retry; use MAYA_MAX_SEARCH_TASKS=1 if 429 persists."
                ) from last_exc
            time.sleep(min(cooldown, remaining))
            continue

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if exc.response.status_code in (429, 503) and attempt < max_attempts - 1:
                cooldown = min(
                    get_arxiv_429_cooldown_sec() * (attempt + 1),
                    max(15.0, get_arxiv_max_fetch_sec() / 3),
                )
                bump_arxiv_cooldown(cooldown)
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(cooldown, remaining))
                    continue
            raise

        return response.text

    if last_exc:
        raise last_exc
    raise RuntimeError("arXiv fetch failed after retries")


def _entries_from_atom_xml(xml_text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    records: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        record = _parse_entry(entry)
        if record:
            records.append(record)
    return records


def _search_arxiv_batched(search_query: str, limit: int) -> list[dict[str, Any]]:
    """
    Paginate arXiv search results in fixed batches to reduce rate-limit pressure.

    Each HTTP call requests at most ``ARXIV_SEARCH_BATCH_SIZE`` (10) papers.
    """

    results: list[dict[str, Any]] = []
    start = 0

    while len(results) < limit:
        remaining = limit - len(results)
        batch_size = min(ARXIV_SEARCH_BATCH_SIZE, remaining)
        params = {
            "search_query": search_query,
            "start": str(start),
            "max_results": str(batch_size),
        }
        try:
            xml_text = _fetch_atom_xml(params)
        except (TimeoutError, httpx.HTTPStatusError):
            if results:
                break
            raise

        batch = _entries_from_atom_xml(xml_text)
        if not batch:
            break
        results.extend(batch)
        if len(batch) < batch_size:
            break
        start += batch_size
        # Next batch uses arxiv_rate_slot inside _fetch_atom_xml; reserve spacing explicitly.
        if len(results) < limit:
            wait_for_arxiv()

    return results[:limit]


def search_arxiv(
    query: str,
    limit: int,
    *,
    arxiv_search_query: str | None = None,
) -> list[dict[str, Any]]:
    """
    Search arXiv and return Maya paper dicts.

    Keyword searches are fetched in batches of ``ARXIV_SEARCH_BATCH_SIZE`` (10)
    per API request, regardless of the total ``limit`` or parallel Searchers.
    """

    if limit < 1:
        return []

    search_query = (arxiv_search_query or "").strip() or build_arxiv_search_query(query)

    # Point lookups (id / DOI) — single small request, not paginated.
    if search_query.startswith("id_list="):
        params = {
            "search_query": search_query,
            "start": "0",
            "max_results": str(min(limit, ARXIV_SEARCH_BATCH_SIZE)),
        }
        xml_text = _fetch_atom_xml(params)
        return _entries_from_atom_xml(xml_text)[:limit]

    return _search_arxiv_batched(search_query, limit)


def fetch_arxiv_by_id(arxiv_id: str) -> dict[str, Any] | None:
    """Fetch one arXiv work by id (e.g. 2401.12345)."""

    aid = arxiv_id.strip().split("v")[0]
    params = {"id_list": aid, "max_results": "1"}
    xml_text = _fetch_atom_xml(params)
    root = ET.fromstring(xml_text)
    for entry in root.findall("atom:entry", ATOM_NS):
        return _parse_entry(entry)
    return None


def fetch_arxiv_by_doi(doi: str) -> dict[str, Any] | None:
    """Try arXiv search by DOI string."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None
    params = {
        "search_query": f"doi:{normalized}",
        "start": "0",
        "max_results": "1",
    }
    xml_text = _fetch_atom_xml(params)
    root = ET.fromstring(xml_text)
    for entry in root.findall("atom:entry", ATOM_NS):
        return _parse_entry(entry)
    return None
