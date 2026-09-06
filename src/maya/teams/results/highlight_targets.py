"""
Highlight count targets for Team 2 Researcher (full PDF vs abstract-only).
"""

from __future__ import annotations

from maya.teams.results.schemas.types import FullPaperDocument

_CHARS_PER_PAGE_ESTIMATE = 2500
_MAX_MIN_HIGHLIGHTS = 35
_MAX_MAX_HIGHLIGHTS = 70


def _page_section_count(document: FullPaperDocument) -> int:
    return sum(
        1
        for section in document.get("sections") or []
        if str(section.get("section_id") or "").startswith("sec_p")
    )


def _estimated_page_count(document: FullPaperDocument) -> int:
    page_sections = _page_section_count(document)
    if page_sections > 0:
        return page_sections

    total_chars = sum(
        len(str(section.get("text") or "")) for section in document.get("sections") or []
    )
    return max(1, total_chars // _CHARS_PER_PAGE_ESTIMATE)


def highlight_targets_for_document(
    document: FullPaperDocument,
    *,
    abstract_only: bool,
) -> tuple[int, int]:
    """
    Return ``(min_highlights, max_highlights)`` for the Researcher prompt.

    Full PDFs target about 1–2 highlights per page (capped for very long papers).
    """

    if abstract_only:
        return 1, 4

    pages = _estimated_page_count(document)
    min_highlights = max(3, min(pages, _MAX_MIN_HIGHLIGHTS))
    max_highlights = min(max(min_highlights * 2, pages * 2), _MAX_MAX_HIGHLIGHTS)
    return min_highlights, max_highlights
