"""
User-uploaded PDFs for Team 2 analysis (G3).

Builds ``ScoredPaper`` + ``FullPaperDocument`` from local PDF bytes.
"""

from __future__ import annotations

import os
import re
import uuid

from maya.config import get_max_section_chars
from maya.safe_errors import PublicError
from maya.teams.research.schemas.types import PaperCandidate, ScoredPaper
from maya.teams.results.schemas.types import FullPaperDocument, PaperSection

_UPLOAD_ID_PREFIX = "upload_"


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    return max(1, int(raw)) if raw.isdigit() else default


def get_max_upload_pdf_bytes() -> int:
    return _env_int("MAYA_MAX_UPLOAD_PDF_MB", 25) * 1024 * 1024


def get_max_upload_pdf_pages() -> int:
    return _env_int("MAYA_MAX_UPLOAD_PDF_PAGES", 500)


def get_max_upload_text_chars() -> int:
    return _env_int("MAYA_MAX_UPLOAD_TEXT_CHARS", 2_000_000)


def get_max_uploads_per_session() -> int:
    return _env_int("MAYA_MAX_UPLOADS_PER_SESSION", 10)


def clean_upload_link(url: str | None) -> str | None:
    """Accept only http(s) links; the UI shows them and the server may fetch them."""

    value = (url or "").strip()
    if not value:
        return None
    if len(value) > 2000 or not re.match(r"https?://[^\s/]+", value, re.IGNORECASE):
        raise PublicError("Paper link must start with http:// or https://")
    return value


def new_upload_candidate_id() -> str:
    return f"{_UPLOAD_ID_PREFIX}{uuid.uuid4().hex[:12]}"


def _sections_from_body(body: str, *, max_chars: int | None = None) -> list[PaperSection]:
    text = (body or "").strip()
    cap = max_chars if max_chars is not None else get_max_section_chars()
    if cap is not None and cap > 0 and len(text) > cap:
        text = text[:cap] + "\n\n[truncated]"

    if not text:
        return []

    parts = re.split(r"\n(?=[A-Z][A-Za-z0-9 ,\-]{3,60}\n)", text)
    sections: list[PaperSection] = []
    if len(parts) <= 1:
        return [
            {
                "section_id": "sec_0",
                "title": "Body",
                "text": text,
                "order": 0,
            }
        ]

    order = 0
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


def build_fullpaper_from_pdf(
    pdf_bytes: bytes,
    *,
    candidate_id: str,
    title: str,
) -> FullPaperDocument:
    """Extract text from PDF bytes into a ``FullPaperDocument``."""

    from maya_papers_mcp.fulltext import PdfLimitError, extract_page_texts_from_pdf
    from maya_papers_mcp.normalize import make_sections_from_pdf_pages

    try:
        page_texts = extract_page_texts_from_pdf(
            pdf_bytes,
            max_pages=get_max_upload_pdf_pages(),
            max_chars=get_max_upload_text_chars(),
        )
    except PdfLimitError as exc:
        raise PublicError(str(exc)) from exc
    except Exception as exc:
        raise PublicError("The PDF could not be read. It may be damaged or encrypted.") from exc

    sections = make_sections_from_pdf_pages(page_texts)
    if not any(s.get("section_id", "").startswith("sec_p") for s in sections):
        body = "\n\n".join(page_texts).strip()
        if not body:
            raise PublicError("PDF contained no extractable text")
        sections = _sections_from_body(body)

    if not sections:
        raise PublicError("Could not build sections from uploaded PDF")

    return {
        "candidate_id": candidate_id,
        "title": title.strip() or "Uploaded paper",
        "source": "user_upload",
        "sections": sections,
    }


def load_fullpaper_from_pdf_file(
    path: str,
    *,
    candidate_id: str,
    title: str,
) -> FullPaperDocument:
    """Load and extract a user-upload PDF from disk (alpha lazy-load path)."""

    from pathlib import Path

    pdf_bytes = Path(path).read_bytes()
    return build_fullpaper_from_pdf(
        pdf_bytes,
        candidate_id=candidate_id,
        title=title,
    )


def build_scored_paper_from_upload(
    *,
    candidate_id: str,
    title: str,
    doi: str | None = None,
    url: str | None = None,
    abstract: str = "",
) -> ScoredPaper:
    """Synthetic ``ScoredPaper`` for a user-provided PDF (not graded by Team 1)."""

    candidate: PaperCandidate = {
        "candidate_id": candidate_id,
        "title": title.strip() or "Uploaded paper",
        "abstract": abstract.strip(),
        "source_db": "user_upload",
        "found_by_task_id": "user_upload",
        "authors": [],
        "tag_ids": [],
    }
    if doi and doi.strip():
        candidate["doi"] = doi.strip()
    if url and url.strip():
        candidate["url"] = url.strip()

    return {
        "candidate": candidate,
        "relevance_score": 0.0,
        "criterion_scores": {},
        "tag_ids": [],
        "extracted": {},
        "scorer_rationale": "User-uploaded PDF (included at G3).",
    }


def register_upload(
    pdf_bytes: bytes,
    *,
    title: str,
    doi: str | None = None,
    url: str | None = None,
    candidate_id: str | None = None,
) -> tuple[ScoredPaper, FullPaperDocument, bytes]:
    """
    Validate PDF, extract text, return scored paper + document + raw bytes.

    Raises:
        ValueError: empty file, too large, or unreadable PDF.
    """

    if not pdf_bytes:
        raise PublicError("PDF file is empty")

    max_bytes = get_max_upload_pdf_bytes()
    if len(pdf_bytes) > max_bytes:
        raise PublicError(f"PDF exceeds limit ({max_bytes // (1024 * 1024)} MB)")
    if not pdf_bytes.startswith(b"%PDF"):
        raise PublicError("The file is not a PDF")
    url = clean_upload_link(url)

    cid = candidate_id or new_upload_candidate_id()
    display_title = title.strip() or "Uploaded paper"
    document = build_fullpaper_from_pdf(pdf_bytes, candidate_id=cid, title=display_title)
    abstract = ""
    for section in document.get("sections") or []:
        if (
            section.get("section_id") == "sec_0"
            or (section.get("title") or "").lower() == "abstract"
        ):
            abstract = (section.get("text") or "")[:2000]
            break
    if not abstract and document.get("sections"):
        abstract = (document["sections"][0].get("text") or "")[:2000]

    scored = build_scored_paper_from_upload(
        candidate_id=cid,
        title=display_title,
        doi=doi,
        url=url,
        abstract=abstract,
    )
    if abstract:
        scored["candidate"]["abstract"] = abstract

    return scored, document, pdf_bytes
