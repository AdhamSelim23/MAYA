"""
In-process ``highlight_sections`` tool — validates quotes against full text.
"""

from __future__ import annotations

import hashlib
from typing import TypedDict

from maya.teams.results.mcp.mapper import quote_in_section
from maya.teams.results.schemas.types import (
    FullPaperDocument,
    HighlightRecordInput,
    HighlightSpan,
    HighlightInputItem,
)


class HighlightToolResult(TypedDict):
    """Outcome of ``highlight_sections``."""

    highlights: list[HighlightSpan]
    rejected_count: int
    error_message: str | None


def make_highlight_id(candidate_id: str, section_id: str, quote: str) -> str:
    """
    Stable highlight id for one run (hash of candidate + section + quote).
    """

    basis = f"{candidate_id}|{section_id}|{quote}"
    digest = hashlib.sha256(basis.encode()).hexdigest()[:10]
    return f"hl_{digest}"


def _section_by_id(document: FullPaperDocument) -> dict[str, str]:
    return {
        s["section_id"]: s["text"]
        for s in document.get("sections") or []
    }


def highlight_sections(
    record: HighlightRecordInput,
    document: FullPaperDocument,
    *,
    allow_normalized_match: bool = True,
) -> HighlightToolResult:
    """
    Validate proposed highlights and return ``HighlightSpan`` list.

    Invalid rows are dropped; ``error_message`` summarizes failures for LLM retry.
    """

    if record.get("candidate_id") != document.get("candidate_id"):
        return {
            "highlights": [],
            "rejected_count": len(record.get("highlights") or []),
            "error_message": (
                f"candidate_id mismatch: record={record.get('candidate_id')} "
                f"document={document.get('candidate_id')}"
            ),
        }

    sections = _section_by_id(document)
    accepted: list[HighlightSpan] = []
    rejected = 0
    messages: list[str] = []

    items: list[HighlightInputItem] = record.get("highlights") or []
    for index, item in enumerate(items):
        section_id = (item.get("section_id") or "").strip()
        quote = (item.get("quote") or "").strip()
        what = (item.get("what_it_is") or "").strip()
        why = (item.get("why_relevant") or "").strip()

        if not section_id or not quote:
            rejected += 1
            messages.append(f"highlight {index}: missing section_id or quote")
            continue
        if not what or not why:
            rejected += 1
            messages.append(f"highlight {index}: missing what_it_is or why_relevant")
            continue

        section_text = sections.get(section_id)
        if section_text is None:
            rejected += 1
            messages.append(f"highlight {index}: unknown section_id {section_id}")
            continue

        if not quote_in_section(quote, section_text, normalized=False):
            if allow_normalized_match and quote_in_section(
                quote, section_text, normalized=True
            ):
                pass
            else:
                rejected += 1
                messages.append(
                    f"highlight {index}: quote not found in section {section_id}"
                )
                continue

        span: HighlightSpan = {
            "highlight_id": make_highlight_id(
                document["candidate_id"], section_id, quote
            ),
            "section_id": section_id,
            "quote": quote,
            "what_it_is": what,
            "why_relevant": why,
        }
        accepted.append(span)

    error_message: str | None = None
    if rejected > 0:
        error_message = "; ".join(messages[:5])
        if len(messages) > 5:
            error_message += f"; ... and {len(messages) - 5} more"

    return {
        "highlights": accepted,
        "rejected_count": rejected,
        "error_message": error_message,
    }
