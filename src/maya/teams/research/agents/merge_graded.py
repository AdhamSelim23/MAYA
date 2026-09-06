"""
Merge parallel Grader fan-in into final ``graded_kept`` / ``rejected`` lists.
"""

from __future__ import annotations

from maya.teams.research.schemas.types import GradedPaper, Team1State


def _dedupe_graded(items: list[GradedPaper]) -> list[GradedPaper]:
    out: list[GradedPaper] = []
    seen: set[str] = set()
    for row in items:
        cid = row["candidate"]["candidate_id"]
        if cid in seen:
            continue
        seen.add(cid)
        out.append(row)
    return out


def _merge_graded_lists(
    prior: list[GradedPaper],
    new: list[GradedPaper],
) -> list[GradedPaper]:
    by_id: dict[str, GradedPaper] = {
        row["candidate"]["candidate_id"]: row for row in prior
    }
    for row in new:
        by_id[row["candidate"]["candidate_id"]] = row
    return list(by_id.values())


def run_merge_graded(state: Team1State) -> dict[str, object]:
    raw_kept = list(state.get("raw_graded_kept") or [])
    raw_rejected = list(state.get("raw_rejected") or [])

    if not raw_kept and not raw_rejected:
        kept = list(state.get("graded_kept") or [])
        rejected = list(state.get("rejected") or [])
    else:
        kept = _dedupe_graded(raw_kept)
        kept_ids = {g["candidate"]["candidate_id"] for g in kept}
        rejected = _dedupe_graded(
            [g for g in raw_rejected if g["candidate"]["candidate_id"] not in kept_ids]
        )

    if state.get("deep_search_round"):
        kept = _merge_graded_lists(list(state.get("prior_graded_kept") or []), kept)
        prior_rejected = list(state.get("prior_rejected") or [])
        kept_ids = {g["candidate"]["candidate_id"] for g in kept}
        rejected = _merge_graded_lists(
            prior_rejected,
            [g for g in rejected if g["candidate"]["candidate_id"] not in kept_ids],
        )

    return {
        "graded_kept": kept,
        "rejected": rejected,
    }
