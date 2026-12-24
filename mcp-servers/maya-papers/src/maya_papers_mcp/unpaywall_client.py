"""
Unpaywall REST API client (DOI → open-access locations).
"""

from __future__ import annotations

from typing import Any

from maya_papers_mcp.config import get_http_timeout_sec, get_unpaywall_email, get_user_agent
from maya_papers_mcp.normalize import maya_paper_record, normalize_doi, parse_arxiv_id_from_url
from maya_papers_mcp.safe_http import safe_client

UNPAYWALL_API = "https://api.unpaywall.org/v2"


def _author_names(raw: dict[str, Any]) -> list[str]:
    z_authors = raw.get("z_authors") or []
    names: list[str] = []
    if isinstance(z_authors, list):
        for item in z_authors:
            if isinstance(item, dict):
                display = (item.get("display_name") or item.get("given") or "").strip()
                if display:
                    names.append(display)
            elif isinstance(item, str) and item.strip():
                names.append(item.strip())
    return names


def lookup_doi(doi: str) -> dict[str, Any]:
    """
    Fetch Unpaywall metadata for a DOI.

    Returns:
        dict with keys: paper (maya record), pdf_url, landing_url, arxiv_id_hint
    """

    normalized = normalize_doi(doi)
    if not normalized:
        raise ValueError("invalid doi")

    email = get_unpaywall_email()
    url = f"{UNPAYWALL_API}/{normalized}"
    headers = {"User-Agent": get_user_agent()}
    with safe_client(timeout=get_http_timeout_sec(), headers=headers) as client:
        response = client.get(url, params={"email": email})
        if response.status_code == 404:
            raise LookupError(f"DOI not found in Unpaywall: {normalized}")
        response.raise_for_status()
        data = response.json()

    title = (data.get("title") or "").strip() or "Untitled"
    year_raw = data.get("year")
    year: int | None = None
    if year_raw is not None:
        try:
            year = int(year_raw)
        except (TypeError, ValueError):
            year = None

    best = data.get("best_oa_location") or {}
    pdf_url = (best.get("url_for_pdf") or "").strip() or None
    landing_url = (best.get("url_for_landing_page") or "").strip() or None
    page_url = landing_url or pdf_url

    arxiv_id_hint = parse_arxiv_id_from_url(page_url) or parse_arxiv_id_from_url(pdf_url)

    paper = maya_paper_record(
        title=title,
        abstract="",
        doi=normalized,
        year=year,
        authors=_author_names(data),
        url=page_url,
        record_id=f"doi:{normalized}",
        source_db="unpaywall",
    )

    return {
        "paper": paper,
        "pdf_url": pdf_url,
        "landing_url": landing_url,
        "arxiv_id_hint": arxiv_id_hint,
        "raw": data,
    }
