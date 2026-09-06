"""
Merge ``paper_analyses`` after parallel Researcher fan-in (dedupe by candidate_id).
"""

from __future__ import annotations

from maya.teams.results.schemas.types import PaperAnalysis, Team2State


def merge_paper_analyses(
    existing: list[PaperAnalysis],
    incoming: list[PaperAnalysis],
) -> list[PaperAnalysis]:
    """
    Concatenate and keep one analysis per ``candidate_id`` (later entry wins).
    """

    by_id: dict[str, PaperAnalysis] = {}
    for item in existing + incoming:
        cid = (item.get("candidate_id") or "").strip()
        if cid:
            by_id[cid] = item
    return list(by_id.values())


def run_merge_analyses(state: Team2State) -> dict[str, object]:
    """
    Dedupe analyses after fan-in from parallel Researchers.

    LangGraph reducer may already append; this node normalizes order and duplicates.
    """

    raw = list(state.get("paper_analyses") or [])
    merged = merge_paper_analyses([], raw)
    return {"paper_analyses": merged}
