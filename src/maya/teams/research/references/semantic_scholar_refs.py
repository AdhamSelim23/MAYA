"""
Fetch cited references for a paper via Semantic Scholar Graph API.
"""

from __future__ import annotations

from typing import Any

import httpx

from maya.teams.research.references.rank import rank_references_for_deep_search
from maya.teams.research.schemas.types import PaperCandidate

_DATACITE_ARXIV_DOI_PREFIX = "10.48550/arxiv."


def arxiv_id_from_datacite_doi(doi: str) -> str | None:
    """
    Extract an arXiv id from a DataCite DOI (e.g. ``10.48550/arxiv.2406.00515``).

    Semantic Scholar resolves ``ARXIV:…`` but often returns 404 for these DOIs.
    """

    normalized = doi.strip().lower()
    if not normalized.startswith(_DATACITE_ARXIV_DOI_PREFIX):
        return None
    aid = doi.strip()[len(_DATACITE_ARXIV_DOI_PREFIX) :]
    return aid or None


def _normalize_doi(raw: str) -> str:
    return raw.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")


def semantic_scholar_paper_id_candidates(candidate: PaperCandidate) -> list[str]:
    """Ordered Semantic Scholar paper ids to try (best resolution first)."""

    seen: set[str] = set()
    ids: list[str] = []

    def add(paper_id: str) -> None:
        pid = paper_id.strip()
        if pid and pid not in seen:
            seen.add(pid)
            ids.append(pid)

    doi = _normalize_doi(candidate.get("doi") or "")
    if doi:
        arxiv_from_doi = arxiv_id_from_datacite_doi(doi)
        if arxiv_from_doi:
            add(f"ARXIV:{arxiv_from_doi}")
        else:
            add(f"DOI:{doi}")

    raw = (candidate.get("raw_source_id") or "").strip()
    if raw.lower().startswith("arxiv:"):
        aid = raw.split(":", 1)[1].strip()
        if aid:
            add(f"ARXIV:{aid}")

    record_id = (candidate.get("candidate_id") or "").strip()
    if record_id.lower().startswith("arxiv:"):
        aid = record_id.split(":", 1)[1].strip()
        if aid:
            add(f"ARXIV:{aid}")

    url = (candidate.get("url") or "").strip().lower()
    if "arxiv.org/abs/" in url:
        aid = url.rsplit("/", 1)[-1].split("v")[0]
        if aid:
            add(f"ARXIV:{aid}")

    return ids


def semantic_scholar_paper_id(candidate: PaperCandidate) -> str | None:
    """Primary Semantic Scholar paper id for ``candidate``."""

    ids = semantic_scholar_paper_id_candidates(candidate)
    return ids[0] if ids else None


def fetch_references(
    candidate: PaperCandidate,
    *,
    limit: int,
    max_pages: int = 2,
    timeout_sec: float = 30.0,  # noqa: ARG001 — kept for API compatibility
) -> list[dict[str, Any]]:
    """
    Return up to ``limit`` reference dicts for ``candidate``.

    References are ranked by in-paper prominence (context count, then
    influential flag, then bibliography order) — not global citation count.
    Uses ``maya_papers_mcp`` rate limiting (1 req/s when API key is set).
    """

    if limit < 1:
        return []

    paper_ids = semantic_scholar_paper_id_candidates(candidate)
    if not paper_ids:
        return []

    from maya_papers_mcp.semantic_scholar_client import fetch_paper_references

    for paper_id in paper_ids:
        try:
            refs = fetch_paper_references(paper_id, limit=limit, max_pages=max_pages)
        except httpx.HTTPStatusError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                continue
            raise
        if refs or paper_id == paper_ids[-1]:
            return rank_references_for_deep_search(refs, limit=limit)
    return []
