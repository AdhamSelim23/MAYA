"""
Merge and dedupe candidate lists after parallel search tasks.
"""

from __future__ import annotations

from maya.teams.research.dedupe import merge_candidates
from maya.teams.research.schemas.types import PaperCandidate, Team1State


def run_merge_candidates(state: Team1State) -> dict[str, object]:
    """
    Dedupe ``candidates`` in place after fan-in from multiple Searchers.

    Records how many papers arrived before dedupe for report stats.
    """

    # Parallel searchers append to ``raw_candidates``; fall back for direct tests.
    raw_list: list[PaperCandidate] = list(state.get("raw_candidates") or [])
    if not raw_list:
        raw_list = list(state.get("candidates") or [])
    retrieved_count = len(raw_list)
    deduped = merge_candidates([], raw_list)
    return {
        "candidates": deduped,
        "candidates_retrieved_count": retrieved_count,
    }
