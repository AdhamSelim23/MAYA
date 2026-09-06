"""Tests for per-page PDF section building."""

from __future__ import annotations

from maya_papers_mcp.normalize import make_sections_from_pdf_pages


def test_make_sections_from_pdf_pages_skips_empty_pages() -> None:
    sections = make_sections_from_pdf_pages(
        ["", "short", "x" * 80, "y" * 100],
        abstract="Paper abstract text here.",
    )
    ids = [s["section_id"] for s in sections]
    assert ids == ["sec_0", "sec_p3", "sec_p4"]
    assert sections[1]["title"] == "Page 3"
