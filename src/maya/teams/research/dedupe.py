"""
Deduplicate paper candidates after parallel Searcher tasks.

Rules from the architecture doc (section E.3):
- Prefer normalized DOI when present.
- Otherwise use normalized title.
- Keep the first occurrence in merge order.
"""

from __future__ import annotations

import re
import string

from maya.teams.research.schemas.types import PaperCandidate


def normalize_doi(doi: str | None) -> str | None:
    """
    Lowercase and strip a DOI for comparison.

    Returns None if the input is empty or missing.
    """

    if not doi or not str(doi).strip():
        return None
    return str(doi).strip().lower()


def normalize_title(title: str) -> str:
    """
    Normalize a title for deduplication when no DOI exists.

    Lowercase, remove punctuation, collapse whitespace.
    """

    lowered = title.lower()
    no_punct = lowered.translate(str.maketrans("", "", string.punctuation))
    collapsed = re.sub(r"\s+", " ", no_punct).strip()
    return collapsed


_ARXIV_DOI_PREFIX = "10.48550/arxiv."
# Preprint-to-publication lag: same-title candidates within this many years are
# treated as the same work for cross-DOI deduplication.
_TITLE_MERGE_YEAR_TOLERANCE = 2


def dedupe_key(candidate: PaperCandidate) -> str:
    """
    Stable key for deduplication.

    Uses ``doi:`` prefix when a DOI is present, else ``title:`` + normalized title.
    """

    doi = normalize_doi(candidate.get("doi"))
    if doi:
        return f"doi:{doi}"
    return f"title:{normalize_title(candidate['title'])}"


def _is_arxiv_doi(doi: str | None) -> bool:
    normalized = normalize_doi(doi)
    return bool(normalized and normalized.startswith(_ARXIV_DOI_PREFIX))


def _candidate_year(candidate: PaperCandidate) -> int | None:
    year = candidate.get("year")
    return year if isinstance(year, int) else None


def _years_compatible(left: int | None, right: int | None) -> bool:
    if left is None or right is None:
        return True
    return abs(left - right) <= _TITLE_MERGE_YEAR_TOLERANCE


def _title_merge_eligible(title: str) -> bool:
    """Only collapse cross-DOI title duplicates for specific (non-generic) titles."""

    normalized = normalize_title(title)
    return len(normalized) >= 25 or len(normalized.split()) >= 4


def _prefer_published(base: PaperCandidate, other: PaperCandidate) -> PaperCandidate:
    """
    Merge two same-work candidates, preferring the published (non-arXiv) DOI.

    Fills missing abstract/year/url/doi on the chosen record from the other.
    """

    base_arxiv = _is_arxiv_doi(base.get("doi"))
    other_arxiv = _is_arxiv_doi(other.get("doi"))
    # Choose the published version as canonical when exactly one is an arXiv DOI.
    if base_arxiv and not other_arxiv:
        primary, secondary = other, base
    else:
        primary, secondary = base, other

    merged: PaperCandidate = dict(primary)  # type: ignore[assignment]
    for field in ("abstract", "year", "url", "doi", "authors"):
        if not merged.get(field) and secondary.get(field):
            merged[field] = secondary[field]  # type: ignore[literal-required]
    return merged


def merge_candidates(
    existing: list[PaperCandidate],
    new: list[PaperCandidate],
) -> list[PaperCandidate]:
    """
    Append ``new`` onto ``existing``, dropping duplicates.

    Two-stage dedup:
    1. Exact key (normalized DOI, else normalized title) — first seen wins.
    2. Cross-DOI same-title merge so an arXiv preprint and its published version
       collapse to one record (preferring the published DOI). Only applied to
       specific titles with compatible publication years.
    """

    seen: set[str] = set()
    deduped: list[PaperCandidate] = []
    for candidate in existing + new:
        key = dedupe_key(candidate)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)

    merged: list[PaperCandidate] = []
    title_index: dict[str, int] = {}
    for candidate in deduped:
        title = candidate.get("title") or ""
        norm = normalize_title(title)
        if norm and _title_merge_eligible(title) and norm in title_index:
            pos = title_index[norm]
            existing_cand = merged[pos]
            if _years_compatible(
                _candidate_year(existing_cand), _candidate_year(candidate)
            ):
                merged[pos] = _prefer_published(existing_cand, candidate)
                continue
        if norm:
            title_index.setdefault(norm, len(merged))
        merged.append(candidate)

    return merged
