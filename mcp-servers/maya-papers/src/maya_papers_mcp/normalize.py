"""
Normalize arXiv / Unpaywall records to Maya MCP paper JSON shapes.
"""

from __future__ import annotations

import re
from typing import Any

_ARXIV_ABS_RE = re.compile(
    r"arxiv\.org/abs/(\d{4}\.\d{4,5}(?:v\d+)?)",
    re.IGNORECASE,
)
_ARXIV_PDF_RE = re.compile(
    r"arxiv\.org/pdf/(\d{4}\.\d{4,5}(?:v\d+)?)",
    re.IGNORECASE,
)
_ARXIV_ID_RE = re.compile(r"^arxiv:(\d{4}\.\d{4,5}(?:v\d+)?)$", re.IGNORECASE)
_DATACITE_ARXIV_DOI_PREFIX = "10.48550/arxiv."
_TITLE_TAG_RE = re.compile(r"<[^>]+>")


def parse_arxiv_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    for pattern in (_ARXIV_ABS_RE, _ARXIV_PDF_RE):
        match = pattern.search(url)
        if match:
            return match.group(1)
    return None


def parse_arxiv_id_from_record_id(record_id: str | None) -> str | None:
    if not record_id:
        return None
    match = _ARXIV_ID_RE.match(record_id.strip())
    if match:
        return match.group(1)
    return None


def arxiv_abs_url(arxiv_id: str) -> str:
    base = arxiv_id.split("v")[0]
    return f"https://arxiv.org/abs/{base}"


def arxiv_pdf_url(arxiv_id: str) -> str:
    base = arxiv_id.split("v")[0]
    return f"https://arxiv.org/pdf/{base}.pdf"


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = str(doi).strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def arxiv_id_from_datacite_doi(doi: str | None) -> str | None:
    """Extract arXiv id from DataCite DOI (e.g. ``10.48550/arxiv.2406.00515``)."""

    normalized = normalize_doi(doi)
    if not normalized:
        return None
    if not normalized.lower().startswith(_DATACITE_ARXIV_DOI_PREFIX):
        return None
    aid = normalized[len(_DATACITE_ARXIV_DOI_PREFIX) :].strip()
    return aid or None


def strip_title_markup(text: str) -> str:
    """Remove inline publisher tags (e.g. ``<scp>…</scp>``) from a title."""

    cleaned = _TITLE_TAG_RE.sub("", text or "")
    return " ".join(cleaned.split())


def maya_paper_record(
    *,
    title: str,
    abstract: str = "",
    doi: str | None = None,
    year: int | None = None,
    authors: list[str] | None = None,
    url: str | None = None,
    record_id: str | None = None,
    source_db: str = "arxiv",
) -> dict[str, Any]:
    """One search / DOI lookup result for Maya ``mapper.py``."""

    arxiv_id = parse_arxiv_id_from_record_id(record_id) or parse_arxiv_id_from_url(url)
    rid = record_id or (f"arxiv:{arxiv_id}" if arxiv_id else None)

    return {
        "title": strip_title_markup(title),
        "abstract": (abstract or "").strip(),
        "doi": normalize_doi(doi),
        "year": year,
        "authors": list(authors or []),
        "url": url,
        "id": rid,
        "source_db": source_db,
    }


def maya_fulltext_paper(
    *,
    title: str,
    sections: list[dict[str, Any]],
    source: str,
) -> dict[str, Any]:
    """Preferred Team 2 full-text response wrapper."""

    return {
        "paper": {
            "title": title.strip(),
            "source": source,
            "sections": sections,
        }
    }


_MIN_PAGE_SECTION_CHARS = 40


def make_sections_from_pdf_pages(
    page_texts: list[str],
    *,
    abstract: str | None = None,
    max_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Build one section per non-empty PDF page (for per-page highlighting)."""

    sections: list[dict[str, Any]] = []
    order = 0

    if abstract and abstract.strip():
        abs_text = abstract.strip()
        if max_chars and len(abs_text) > max_chars // 4:
            abs_text = abs_text[: max_chars // 4] + "..."
        sections.append(
            {
                "section_id": "sec_0",
                "title": "Abstract",
                "text": abs_text,
                "order": order,
            }
        )
        order += 1

    for page_no, raw in enumerate(page_texts, start=1):
        text = (raw or "").strip()
        if len(text) < _MIN_PAGE_SECTION_CHARS:
            continue
        if max_chars and len(text) > max_chars:
            text = text[:max_chars] + "\n\n[truncated]"
        sections.append(
            {
                "section_id": f"sec_p{page_no}",
                "title": f"Page {page_no}",
                "text": text,
                "order": order,
            }
        )
        order += 1

    return sections


def make_sections_from_text(
    body: str,
    *,
    abstract: str | None = None,
    max_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Build Maya section list (Abstract + Body or heuristic splits)."""

    text = (body or "").strip()
    if max_chars and len(text) > max_chars:
        text = text[:max_chars] + "\n\n[truncated]"

    sections: list[dict[str, Any]] = []
    order = 0

    if abstract and abstract.strip():
        abs_text = abstract.strip()
        if max_chars and len(abs_text) > max_chars // 4:
            abs_text = abs_text[: max_chars // 4] + "..."
        sections.append(
            {
                "section_id": "sec_0",
                "title": "Abstract",
                "text": abs_text,
                "order": order,
            }
        )
        order += 1

    if not text:
        return sections

    parts = re.split(r"\n(?=[A-Z][A-Za-z0-9 ,\-]{3,60}\n)", text)
    if len(parts) <= 1:
        sections.append(
            {
                "section_id": f"sec_{order}",
                "title": "Body",
                "text": text,
                "order": order,
            }
        )
        return sections

    for idx, part in enumerate(parts):
        chunk = part.strip()
        if not chunk:
            continue
        lines = chunk.split("\n", 1)
        heading = lines[0].strip()[:80] or f"Section {idx}"
        body_text = lines[1].strip() if len(lines) > 1 else chunk
        sections.append(
            {
                "section_id": f"sec_{order}",
                "title": heading,
                "text": body_text,
                "order": order,
            }
        )
        order += 1

    return sections
