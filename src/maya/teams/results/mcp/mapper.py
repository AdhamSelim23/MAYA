"""
Map MCP full-text payloads to ``FullPaperDocument``.

This is the ONLY module that should translate vendor-specific full-text JSON.
"""

from __future__ import annotations

import json
import re
from typing import Any

from maya.config import get_max_section_chars
from maya.teams.results.schemas.types import FullPaperDocument, PaperSection

_SECTION_KEYS = ("sections", "parts", "chunks")
_PLAIN_TEXT_KEYS = ("plain_text", "full_text", "body", "text", "content")
_TITLE_KEYS = ("title", "paper_title", "name")
_SECTION_ID_KEYS = ("section_id", "id", "key")
_SECTION_TITLE_KEYS = ("title", "heading", "name", "label")
_SECTION_TEXT_KEYS = ("text", "content", "body")
_SECTION_ORDER_KEYS = ("order", "index", "position")


def _first_value(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in record and record[key] is not None:
            return record[key]
    return None


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_fulltext_record_from_tool_result(payload: Any) -> dict[str, Any] | None:
    """
    Normalize MCP tool output into one paper dict.

    Accepts a paper object, or a wrapper with ``paper`` / ``document`` / ``result``.
    """

    if payload is None:
        return None

    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None

    if isinstance(payload, dict):
        for key in ("paper", "document", "result", "fulltext"):
            nested = payload.get(key)
            if isinstance(nested, dict):
                return nested
        if _first_value(payload, _TITLE_KEYS) or _first_value(payload, _PLAIN_TEXT_KEYS):
            return payload
        if _first_value(payload, _SECTION_KEYS):
            return payload

    return None


def _section_from_dict(raw: dict[str, Any], fallback_order: int) -> PaperSection | None:
    text_raw = _first_value(raw, _SECTION_TEXT_KEYS)
    if text_raw is None or not str(text_raw).strip():
        return None

    section_id_raw = _first_value(raw, _SECTION_ID_KEYS)
    section_id = (
        str(section_id_raw).strip()
        if section_id_raw is not None
        else f"sec_{fallback_order}"
    )

    title_raw = _first_value(raw, _SECTION_TITLE_KEYS)
    title = str(title_raw).strip() if title_raw is not None else f"Section {fallback_order}"

    order_raw = _first_value(raw, _SECTION_ORDER_KEYS)
    try:
        order = int(order_raw) if order_raw is not None else fallback_order
    except (TypeError, ValueError):
        order = fallback_order

    return {
        "section_id": section_id,
        "title": title,
        "text": str(text_raw),
        "order": order,
    }


def _sections_from_record(record: dict[str, Any]) -> list[PaperSection]:
    sections_raw = _first_value(record, _SECTION_KEYS)
    if isinstance(sections_raw, list) and sections_raw:
        sections: list[PaperSection] = []
        for index, item in enumerate(sections_raw):
            if isinstance(item, dict):
                section = _section_from_dict(item, index)
                if section is not None:
                    sections.append(section)
        if sections:
            sections.sort(key=lambda s: s["order"])
            return sections

    plain = _first_value(record, _PLAIN_TEXT_KEYS)
    if plain is not None and str(plain).strip():
        return [
            {
                "section_id": "sec_0",
                "title": "Body",
                "text": str(plain),
                "order": 0,
            }
        ]

    return []


def mcp_payload_to_fullpaper(
    payload: Any,
    *,
    candidate_id: str,
    title: str,
    source: str = "mcp_papers",
) -> FullPaperDocument:
    """
    Convert MCP full-text tool output into a ``FullPaperDocument``.

    Raises:
        ValueError: if no usable sections or plain text were found.
    """

    record = extract_fulltext_record_from_tool_result(payload)
    if record is None:
        raise ValueError("MCP fulltext response did not contain a paper document")

    title_raw = _first_value(record, _TITLE_KEYS)
    doc_title = str(title_raw).strip() if title_raw else title

    sections = _sections_from_record(record)
    if not sections:
        raise ValueError("MCP fulltext response has no sections or plain text")

    plain_raw = _first_value(record, _PLAIN_TEXT_KEYS)
    plain_text = str(plain_raw) if plain_raw is not None else None

    document: FullPaperDocument = {
        "candidate_id": candidate_id,
        "title": doc_title,
        "source": str(_first_value(record, ("source", "source_db")) or source),
        "sections": sections,
    }
    if plain_text is not None:
        document["plain_text"] = plain_text
    return document


def truncate_fullpaper_sections(
    document: FullPaperDocument,
    *,
    max_chars: int | None = None,
) -> FullPaperDocument:
    """
    Truncate section text to a per-paper character budget (architecture §F.5).

    Appends ``[truncated]`` when text is cut. Does not mutate the input dict.
    """

    limit = max_chars if max_chars is not None else get_max_section_chars()
    if limit is None or limit <= 0:
        return document

    new_sections: list[PaperSection] = []
    for section in document.get("sections") or []:
        text = section.get("text", "")
        if len(text) > limit:
            text = text[:limit] + "\n[truncated]"
        new_sections.append(
            {
                "section_id": section["section_id"],
                "title": section["title"],
                "text": text,
                "order": section["order"],
            }
        )

    truncated: FullPaperDocument = {
        "candidate_id": document["candidate_id"],
        "title": document["title"],
        "source": document["source"],
        "sections": new_sections,
    }
    if "plain_text" in document:
        truncated["plain_text"] = document.get("plain_text")
    if document.get("fetch_error"):
        truncated["fetch_error"] = document["fetch_error"]
    return truncated


def quote_in_section(quote: str, section_text: str, *, normalized: bool = False) -> bool:
    """
    Return True if ``quote`` appears in ``section_text``.

    Tries case-sensitive match first; optional whitespace-normalized fallback.
    """

    if not quote or not section_text:
        return False
    if quote in section_text:
        return True
    if not normalized:
        return False
    return _normalize_whitespace(quote) in _normalize_whitespace(section_text)
