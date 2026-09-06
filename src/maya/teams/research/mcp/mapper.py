"""
Map MCP paper records to canonical ``PaperCandidate`` dicts.

This is the ONLY module that should translate vendor-specific JSON shapes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from maya.teams.research.schemas.types import PaperCandidate
from maya.teams.research.text_markup import strip_title_markup

# Common keys from different MCP servers (aliases).
_TITLE_KEYS = ("title", "paper_title", "name")
_ABSTRACT_KEYS = ("abstract", "summary", "description")
_DOI_KEYS = ("doi", "DOI")
_YEAR_KEYS = ("year", "publication_year")
_AUTHOR_KEYS = ("authors", "author_list", "author")
_URL_KEYS = ("url", "link", "open_access_url")
_ID_KEYS = ("id", "work_id", "paper_id", "raw_source_id")
_SOURCE_KEYS = ("source_db", "source", "database")


def _first_value(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """Return the first present value for any of the given keys."""

    for key in keys:
        if key in record and record[key] is not None:
            return record[key]
    return None


def _normalize_authors(raw: Any) -> list[str]:
    """Turn authors field into a list of strings."""

    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(a).strip() for a in raw if str(a).strip()]
    if isinstance(raw, str):
        # Comma-separated string from some APIs.
        return [part.strip() for part in raw.split(",") if part.strip()]
    return [str(raw).strip()]


def make_candidate_id(record: dict[str, Any], task_id: str) -> str:
    """
    Build a stable id for deduplication within a Team 1 run.

    Prefer DOI; otherwise hash normalized title + year.
    """

    doi_raw = _first_value(record, _DOI_KEYS)
    if doi_raw and str(doi_raw).strip():
        normalized = str(doi_raw).strip().lower()
        digest = hashlib.sha256(f"doi:{normalized}".encode()).hexdigest()[:12]
        return f"cand_{digest}"

    title = _first_value(record, _TITLE_KEYS) or ""
    year = _first_value(record, _YEAR_KEYS)
    basis = f"{str(title).strip().lower()}|{year}"
    digest = hashlib.sha256(basis.encode()).hexdigest()[:12]
    return f"cand_{digest}"


def mcp_record_to_candidate(record: dict[str, Any], task_id: str) -> PaperCandidate:
    """
    Convert one MCP paper object into a ``PaperCandidate``.

    Raises:
        ValueError: if title is missing entirely.
    """

    title_raw = _first_value(record, _TITLE_KEYS)
    if title_raw is None or not str(title_raw).strip():
        raise ValueError("MCP paper record must include a non-empty title")

    title = strip_title_markup(str(title_raw).strip())
    abstract_raw = _first_value(record, _ABSTRACT_KEYS)
    abstract = str(abstract_raw).strip() if abstract_raw is not None else ""

    doi_raw = _first_value(record, _DOI_KEYS)
    doi = str(doi_raw).strip() if doi_raw else None

    year_raw = _first_value(record, _YEAR_KEYS)
    year: int | None = None
    if year_raw is not None:
        try:
            year = int(year_raw)
        except (TypeError, ValueError):
            year = None

    url_raw = _first_value(record, _URL_KEYS)
    url = str(url_raw).strip() if url_raw else None

    raw_id = _first_value(record, _ID_KEYS)
    raw_source_id = str(raw_id) if raw_id is not None else None

    source_raw = _first_value(record, _SOURCE_KEYS)
    source_db = str(source_raw).strip() if source_raw else "mcp_academic"

    candidate: PaperCandidate = {
        "candidate_id": make_candidate_id(record, task_id),
        "title": title,
        "abstract": abstract,
        "source_db": source_db,
        "found_by_task_id": task_id,
        "authors": _normalize_authors(_first_value(record, _AUTHOR_KEYS)),
        "tag_ids": [],
    }
    if doi:
        candidate["doi"] = doi
    if year is not None:
        candidate["year"] = year
    if url:
        candidate["url"] = url
    if raw_source_id:
        candidate["raw_source_id"] = raw_source_id

    return candidate


def extract_records_from_tool_result(payload: Any) -> list[dict[str, Any]]:
    """
    Normalize MCP tool output into a list of paper dicts.

    Accepts:
    - list of dicts
    - dict with ``results``, ``papers``, ``items``, or ``works``
    - JSON string (some servers return text)
    """

    if payload is None:
        return []

    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []

    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]

    if isinstance(payload, dict):
        for key in ("results", "papers", "items", "works"):
            nested = payload.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        # Single paper object (e.g. get_paper_by_doi).
        if _first_value(payload, _TITLE_KEYS):
            return [payload]

    return []
