"""
Classify full-text fetch outcomes for Team 2 analysis and UI tags.
"""

from __future__ import annotations

from typing import Literal

FulltextAccess = Literal[
    "full_pdf",
    "user_upload",
    "abstract_only",
    "pdf_download_failed",
    "text_extraction_failed",
    "upload_missing",
]


def classify_fetch_error(error: str | None) -> FulltextAccess:
    """Map MCP / fetch error text to an access category."""

    msg = (error or "").lower()
    if any(
        token in msg
        for token in (
            "extractable",
            "no sections",
            "no text",
            "contained no",
            "empty body",
        )
    ):
        return "text_extraction_failed"
    return "pdf_download_failed"


def access_label(access: str | None) -> str | None:
    """Short GUI label for ``fulltext_access``; None when full PDF was used."""

    labels = {
        "user_upload": "User PDF",
        "abstract_only": "Abstract only",
        "pdf_download_failed": "PDF unavailable",
        "text_extraction_failed": "Text not extracted",
        "upload_missing": "Upload missing",
    }
    return labels.get(access or "")


def access_from_analysis(analysis: dict) -> str:
    return str(analysis.get("fulltext_access") or "full_pdf")


def no_highlights_reason(analysis: dict) -> str | None:
    """
    Human-readable explanation when ``highlights`` is empty.

    Returns None when highlights exist.
    """

    highlights = analysis.get("highlights") or []
    if highlights:
        return None

    access = access_from_analysis(analysis)
    status = analysis.get("analysis_status") or ""
    fetch_err = (analysis.get("fetch_error") or "").strip()
    err = (analysis.get("error") or "").strip()
    detail = err or fetch_err

    if status == "failed":
        if access == "pdf_download_failed":
            return detail or "PDF could not be downloaded (no open-access PDF was found)."
        if access == "text_extraction_failed":
            return detail or "PDF was downloaded but contained no extractable text."
        return detail or "Full-text analysis failed for this paper."

    if access == "pdf_download_failed":
        return (
            detail
            or "PDF could not be downloaded; analysis used only the abstract when available."
        )

    if access == "text_extraction_failed":
        return detail or "PDF was retrieved but text could not be extracted from it."

    if access == "abstract_only":
        if detail:
            return f"Only the abstract was available for analysis. {detail}"
        return (
            "Only the abstract was available (no full PDF). "
            "The model did not produce highlight quotes that matched the abstract text."
        )

    if detail:
        if "highlight" in detail.lower() or "quote" in detail.lower():
            return detail
        return f"No highlights were recorded. {detail}"

    if status == "partial":
        return (
            "Analysis completed with a summary only; no highlight quotes passed "
            "validation (quotes must match source text exactly)."
        )

    return (
        "No highlight passages were recorded for this paper "
        "(none matched the source text or met validation rules)."
    )
