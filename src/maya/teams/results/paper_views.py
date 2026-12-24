"""
Build GUI-facing paper views (sections + highlights + PDF URLs) from Team 2 state.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from maya.teams.research.schemas.types import PaperCandidate
from maya.teams.results.fulltext_access import access_from_analysis, no_highlights_reason
from maya.teams.results.schemas.types import (
    FullPaperDocument,
    HighlightSpan,
    PaperAnalysis,
    PaperViewEntry,
    PaperViewSection,
)

if TYPE_CHECKING:
    pass

_ARXIV_ID_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/)?(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)",
    re.IGNORECASE,
)
_ARXIV_PDF_URL_RE = re.compile(
    r"arxiv\.org/pdf/(\d{4}\.\d{4,5}(?:v\d+)?)",
    re.IGNORECASE,
)


def _parse_arxiv_id(value: str | None) -> str | None:
    """
    Extract an arXiv id from a URL, ``arxiv:…`` record id, or bare id string.

    Does not scan generic DOI strings (journal DOIs often contain ``2023.10496``-like
    fragments that are not arXiv ids).
    """

    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None

    lowered = text.lower()
    if lowered.startswith("arxiv:"):
        aid = text.split(":", 1)[1].strip()
        return aid.split("v")[0] or None

    if "arxiv.org" in lowered:
        pdf_match = _ARXIV_PDF_URL_RE.search(text)
        if pdf_match:
            return pdf_match.group(1)
        match = _ARXIV_ID_RE.search(text.replace(".pdf", ""))
        if match:
            return match.group(1)

    if re.match(r"^\d{4}\.\d{4,5}(?:v\d+)?$", text):
        return text.split("v")[0]
    if re.match(r"^[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?$", text, re.IGNORECASE):
        return text.split("v")[0]
    return None


def _without_api_key(url: str | None) -> str | None:
    """OpenAlex content links carry the visitor's key; views are sent to the browser."""

    if not url or "api_key=" not in url:
        return url
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() != "api_key"]
    return urlunsplit(parts._replace(query=urlencode(query)))


def resolve_pdf_for_candidate(
    candidate: PaperCandidate,
) -> tuple[str | None, str | None]:
    """
    Resolve an open-access PDF URL for a paper candidate.

    Uses arXiv / direct PDF URLs without extra network calls; falls back to
    ``maya_papers_mcp`` Unpaywall lookup when a DOI is present.
    """

    url = (candidate.get("url") or "").strip()
    doi = candidate.get("doi")
    raw = candidate.get("raw_source_id") or ""

    try:
        from maya_papers_mcp.normalize import arxiv_id_from_datacite_doi, normalize_doi

        arxiv_from_doi = arxiv_id_from_datacite_doi(normalize_doi(doi))
    except ImportError:
        arxiv_from_doi = None

    if arxiv_from_doi:
        base = arxiv_from_doi.split("v")[0]
        return f"https://arxiv.org/pdf/{base}.pdf", "arxiv"

    arxiv_id = _parse_arxiv_id(url) or _parse_arxiv_id(raw)
    if arxiv_id:
        base = arxiv_id.split("v")[0]
        return f"https://arxiv.org/pdf/{base}.pdf", "arxiv"

    if url.lower().endswith(".pdf"):
        return url, "direct"

    if "arxiv.org/pdf/" in url.lower():
        return url, "arxiv"

    if doi:
        try:
            from maya_papers_mcp.fulltext import resolve_pdf_url

            from maya.conductor.credential_context import papers_client_context

            with papers_client_context():
                pdf_url, source, _abstract = resolve_pdf_url(
                    doi=str(doi).strip(),
                    url=url or None,
                    title=candidate.get("title"),
                )
            return _without_api_key(pdf_url), source
        except Exception:
            return None, None

    return None, None


def _sections_for_paper(
    doc: FullPaperDocument | None,
    highlights: list[HighlightSpan],
) -> list[PaperViewSection]:
    hl_by_section: dict[str, list[HighlightSpan]] = {}
    for span in highlights:
        sid = span.get("section_id") or ""
        hl_by_section.setdefault(sid, []).append(span)

    if not doc:
        return []

    sections: list[PaperViewSection] = []
    for sec in sorted(doc.get("sections") or [], key=lambda s: int(s.get("order", 0))):
        sid = sec.get("section_id") or ""
        sections.append(
            {
                "section_id": sid,
                "title": sec.get("title") or sid,
                "text": sec.get("text") or "",
                "order": int(sec.get("order", 0)),
                "highlights": hl_by_section.get(sid, []),
            }
        )
    return sections


def build_paper_views(
    analyses: list[PaperAnalysis],
    fulltext_cache: dict[str, FullPaperDocument],
    *,
    rank_order: list[str] | None = None,
    find_pdf_links: bool = True,
) -> list[PaperViewEntry]:
    """
    Assemble per-paper reader payloads for the Conductor GUI.

    Includes analyses with status ``ok``, ``partial``, or ``failed`` (even with zero highlights).
    Order follows ``rank_order`` when provided, otherwise Team 1 relevance score.
    Finding PDF links can take a slow online lookup per paper; ``find_pdf_links=False``
    skips it.
    """

    usable = [a for a in analyses if a.get("analysis_status") in ("ok", "partial", "failed")]
    rank_index = {cid: i for i, cid in enumerate(rank_order or [])}

    def sort_key(analysis: PaperAnalysis) -> tuple[int, float, str]:
        cid = analysis["candidate_id"]
        sp = analysis["scored_paper"]
        team1 = float(sp.get("relevance_score", 0))
        return (rank_index.get(cid, 10_000), -team1, cid)

    usable.sort(key=sort_key)

    views: list[PaperViewEntry] = []
    seen_ids: set[str] = set()
    for analysis in usable:
        cid = analysis["candidate_id"]
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        doc = fulltext_cache.get(cid)
        highlights = list(analysis.get("highlights") or [])
        sections = _sections_for_paper(doc, highlights)

        candidate = analysis["scored_paper"]["candidate"]
        access = access_from_analysis(analysis)
        pdf_url, pdf_source = None, None
        if find_pdf_links and access in ("full_pdf", "user_upload"):
            pdf_url, pdf_source = resolve_pdf_for_candidate(candidate)

        entry: PaperViewEntry = {
            "candidate_id": cid,
            "title": candidate.get("title") or (doc.get("title") if doc else None) or cid,
            "executive_summary": analysis.get("executive_summary") or "",
            "analysis_status": analysis.get("analysis_status") or "partial",
            "sections": sections,
            "highlights": highlights,
        }
        if pdf_url:
            entry["pdf_url"] = pdf_url
            if pdf_source:
                entry["pdf_source"] = pdf_source
        if candidate.get("doi"):
            entry["doi"] = candidate.get("doi")
        if candidate.get("url"):
            entry["url"] = candidate.get("url")
        if candidate.get("source_db"):
            entry["source_db"] = candidate.get("source_db")
        if candidate.get("raw_source_id"):
            entry["raw_source_id"] = candidate.get("raw_source_id")
        if access != "full_pdf":
            entry["fulltext_access"] = access
        reason = no_highlights_reason(analysis)
        if reason:
            entry["no_highlights_reason"] = reason
        if analysis.get("fetch_error"):
            entry["fetch_error"] = analysis.get("fetch_error")
        if analysis.get("error"):
            entry["error"] = analysis.get("error")
        views.append(entry)

    return views
