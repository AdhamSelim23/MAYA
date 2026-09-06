"""
Merge parallel Scorer fan-in into final ``scored`` list.
"""

from __future__ import annotations

from maya.conductor.research_settings import get_deep_search_refs_per_paper
from maya.teams.research.schemas.types import ScoredPaper, Team1State


def _dedupe_scored(items: list[ScoredPaper]) -> list[ScoredPaper]:
    out: list[ScoredPaper] = []
    seen: set[str] = set()
    for row in items:
        cid = row["candidate"]["candidate_id"]
        if cid in seen:
            continue
        seen.add(cid)
        out.append(row)
    return out


def _cap_deep_search_per_parent(
    scored: list[ScoredPaper],
    *,
    refs_per_paper: int,
) -> list[ScoredPaper]:
    """Keep at most ``refs_per_paper`` deep-search results per parent paper."""

    if refs_per_paper < 1:
        return scored

    passthrough: list[ScoredPaper] = []
    by_parent: dict[str, list[ScoredPaper]] = {}

    for row in scored:
        parent_id = (row.get("candidate") or {}).get("deep_search_source_candidate_id")
        if not parent_id:
            passthrough.append(row)
            continue
        by_parent.setdefault(str(parent_id), []).append(row)

    capped = list(passthrough)
    for rows in by_parent.values():
        rows.sort(key=lambda r: r.get("relevance_score", 0), reverse=True)
        capped.extend(rows[:refs_per_paper])

    capped.sort(key=lambda p: p.get("relevance_score", 0), reverse=True)
    return capped


def _merge_scored_lists(
    prior: list[ScoredPaper],
    new: list[ScoredPaper],
) -> list[ScoredPaper]:
    by_id: dict[str, ScoredPaper] = {}
    for row in prior:
        by_id[row["candidate"]["candidate_id"]] = row
    for row in new:
        cid = row["candidate"]["candidate_id"]
        existing = by_id.get(cid)
        if existing is None:
            by_id[cid] = row
            continue
        if row.get("relevance_score", 0) >= existing.get("relevance_score", 0):
            by_id[cid] = row
    merged = list(by_id.values())
    merged.sort(key=lambda p: p.get("relevance_score", 0), reverse=True)
    return merged


def run_merge_scored(state: Team1State) -> dict[str, object]:
    raw_scored = list(state.get("raw_scored") or [])
    if raw_scored:
        scored = _dedupe_scored(raw_scored)
    else:
        scored = list(state.get("scored") or [])

    if state.get("deep_search_round"):
        refs_per_paper = int(
            state.get("deep_search_refs_per_paper") or get_deep_search_refs_per_paper()
        )
        scored = _cap_deep_search_per_parent(scored, refs_per_paper=refs_per_paper)
        prior = list(state.get("prior_scored") or [])
        scored = _merge_scored_lists(prior, scored)
        return {
            "scored": scored,
            "deep_search_completed": True,
            "deep_search_round": False,
        }

    return {"scored": scored}
