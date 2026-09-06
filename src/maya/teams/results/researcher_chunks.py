"""
Split full-paper documents into LLM-sized chunks for multi-pass Researcher analysis.
"""

from __future__ import annotations

from maya.llm_budget import get_researcher_chunk_section_budget
from maya.teams.results.schemas.types import FullPaperDocument


def _format_section_block(section: dict) -> str:
    header = f"### [{section['section_id']}] {section['title']}\n"
    return header + (section.get("text") or "")


def _expand_section_to_blocks(section: dict, budget: int) -> list[dict]:
    """
    Split one oversized section across multiple LLM blocks (same ``section_id``).

    Keeps quotes valid against the full section text in highlight validation.
    """

    block = _format_section_block(section)
    if len(block) <= budget:
        return [section]

    header = f"### [{section['section_id']}] {section['title']}\n"
    text_budget = max(1500, budget - len(header))
    text = section.get("text") or ""
    if len(text) <= text_budget:
        return [section]

    parts: list[dict] = []
    order_base = section.get("order", 0)
    start = 0
    part_no = 0
    while start < len(text):
        part_no += 1
        parts.append(
            {
                **section,
                "text": text[start : start + text_budget],
                "order": order_base + (part_no * 0.0001),
            }
        )
        start += text_budget
    return parts


def formatted_sections_char_count(document: FullPaperDocument) -> int:
    """Characters needed to format all sections (as sent in ``full_text``)."""

    sections = list(document.get("sections") or [])
    if not sections:
        return 0
    total = sum(len(_format_section_block(section)) + 2 for section in sections)
    return max(0, total - 2)


def needs_multi_pass_analysis(
    document: FullPaperDocument,
    *,
    max_chars: int | None = None,
) -> bool:
    budget = max_chars if max_chars is not None else get_researcher_chunk_section_budget()
    return formatted_sections_char_count(document) > budget


def split_document_into_researcher_chunks(
    document: FullPaperDocument,
    *,
    max_chars: int | None = None,
) -> list[FullPaperDocument]:
    """
    Group whole sections into chunks that each fit one Researcher LLM call.

    Never truncates section text; oversized single sections become their own chunk.
    """

    budget = max_chars if max_chars is not None else get_researcher_chunk_section_budget()
    sections = sorted(
        list(document.get("sections") or []),
        key=lambda section: section.get("order", 0),
    )
    if not sections:
        return [document]

    if formatted_sections_char_count(document) <= budget:
        return [document]

    expanded_sections: list[dict] = []
    for section in sections:
        expanded_sections.extend(_expand_section_to_blocks(section, budget))

    chunk_sections: list[list[dict]] = []
    current: list[dict] = []
    current_size = 0

    for section in expanded_sections:
        block = _format_section_block(section)
        size = len(block) + (2 if current else 0)

        if current and current_size + size > budget:
            chunk_sections.append(current)
            current = []
            current_size = 0

        current.append(section)
        current_size += size

    if current:
        chunk_sections.append(current)

    base = {key: value for key, value in document.items() if key != "sections"}
    return [{**base, "sections": group} for group in chunk_sections]
