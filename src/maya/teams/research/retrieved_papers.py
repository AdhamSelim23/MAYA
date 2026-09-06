"""
Build handoff lists that include every retrieved candidate (not only scored keeps).
"""

from __future__ import annotations

from maya.teams.research.schemas.types import (
    GradedPaper,
    PaperCandidate,
    RetrievedPaperEntry,
    ScoredPaper,
)


def _union_candidates_for_report(
    candidates: list[PaperCandidate],
    *,
    rejected: list[GradedPaper],
    graded_kept: list[GradedPaper],
    scored: list[ScoredPaper],
) -> list[PaperCandidate]:
    """
    All candidates that appear in grader/scorer outcomes.

    After deep search, ``candidates`` may only list the latest search wave while
    ``rejected`` / ``graded_kept`` still include earlier passes.
    """

    by_id: dict[str, PaperCandidate] = {}
    for cand in candidates:
        by_id[cand["candidate_id"]] = cand
    for graded in (*graded_kept, *rejected):
        cand = graded["candidate"]
        by_id[cand["candidate_id"]] = cand
    for row in scored:
        cand = row["candidate"]
        by_id[cand["candidate_id"]] = cand
    return list(by_id.values())


def build_retrieved_paper_entries(
    candidates: list[PaperCandidate],
    *,
    rejected: list[GradedPaper],
    graded_kept: list[GradedPaper],
    scored: list[ScoredPaper],
) -> list[RetrievedPaperEntry]:
    """Merge search, grader, and scorer outcomes keyed by ``candidate_id``."""

    reject_map = {g["candidate"]["candidate_id"]: g for g in rejected}
    keep_map = {g["candidate"]["candidate_id"]: g for g in graded_kept}
    score_map = {s["candidate"]["candidate_id"]: s for s in scored}

    entries: list[RetrievedPaperEntry] = []
    for cand in _union_candidates_for_report(
        candidates,
        rejected=rejected,
        graded_kept=graded_kept,
        scored=scored,
    ):
        cid = cand["candidate_id"]
        if cid in score_map:
            sp = score_map[cid]
            g = keep_map.get(cid, {})
            entries.append(
                {
                    "candidate": cand,
                    "grader_decision": "keep",
                    "grader_reason": g.get("grader_reason", ""),
                    "grader_tier": g.get("grader_tier"),
                    "matched_facets": g.get("matched_facets"),
                    "failed_facets": g.get("failed_facets"),
                    "relevance_score": float(sp.get("relevance_score", 0.0)),
                    "scorer_rationale": sp.get("scorer_rationale", ""),
                }
            )
        elif cid in keep_map:
            g = keep_map[cid]
            entries.append(
                {
                    "candidate": cand,
                    "grader_decision": "keep",
                    "grader_reason": g.get("grader_reason", ""),
                    "grader_tier": g.get("grader_tier"),
                    "matched_facets": g.get("matched_facets"),
                    "failed_facets": g.get("failed_facets"),
                    "relevance_score": None,
                    "scorer_rationale": "",
                }
            )
        elif cid in reject_map:
            g = reject_map[cid]
            entries.append(
                {
                    "candidate": cand,
                    "grader_decision": "reject",
                    "grader_reason": g.get("grader_reason", ""),
                    "grader_tier": g.get("grader_tier"),
                    "matched_facets": g.get("matched_facets"),
                    "failed_facets": g.get("failed_facets"),
                    "relevance_score": None,
                    "scorer_rationale": "",
                }
            )
        else:
            entries.append(
                {
                    "candidate": cand,
                    "grader_decision": "not_graded",
                    "grader_reason": "",
                    "relevance_score": None,
                    "scorer_rationale": "",
                }
            )

    entries.sort(
        key=lambda e: (
            e.get("relevance_score") is None,
            -(float(e["relevance_score"]) if e.get("relevance_score") is not None else 0.0),
        ),
    )
    return entries


def entry_to_scored_paper(entry: RetrievedPaperEntry) -> ScoredPaper:
    """Convert a retrieved entry to ``ScoredPaper`` for G3 / Team 2."""

    score = entry.get("relevance_score")
    rationale = entry.get("scorer_rationale") or entry.get("grader_reason") or ""
    return {
        "candidate": entry["candidate"],
        "relevance_score": float(score) if score is not None else 0.0,
        "criterion_scores": {},
        "tag_ids": list(entry["candidate"].get("tag_ids") or []),
        "extracted": {},
        "scorer_rationale": rationale,
    }


def rejected_entries(retrieved: list[RetrievedPaperEntry]) -> list[RetrievedPaperEntry]:
    """Entries the grader marked ``reject``."""

    return [e for e in retrieved if e.get("grader_decision") == "reject"]


def all_selectable_papers(report: dict) -> list[ScoredPaper]:
    """
    Pool of papers the user may select at G3 (scored keeps + any retrieved candidate).
    """

    papers = list(report.get("papers") or [])
    by_id: dict[str, ScoredPaper] = {
        p["candidate"]["candidate_id"]: p for p in papers
    }
    for entry in report.get("retrieved_papers") or []:
        cand = entry.get("candidate") or {}
        cid = cand.get("candidate_id")
        if cid and cid not in by_id:
            by_id[cid] = entry_to_scored_paper(entry)
    return list(by_id.values())


def papers_for_handoff(
    scored: list[ScoredPaper],
    retrieved: list[RetrievedPaperEntry],
    *,
    min_relevance_score: float | None = None,
) -> list[ScoredPaper]:
    """
    Papers passed to Team 2 / G3.

    Drops scored papers below ``min_relevance_score`` when any paper clears the bar,
    so unrelated arXiv hits (score 0) do not fill the selection list.
    """

    from maya.config import get_min_relevance_score_for_handoff

    threshold = (
        min_relevance_score
        if min_relevance_score is not None
        else get_min_relevance_score_for_handoff()
    )
    if scored:
        above = [
            p
            for p in scored
            if float(p.get("relevance_score", 0.0)) >= threshold
        ]
        if above:
            return above
        return []
    return [entry_to_scored_paper(e) for e in retrieved]
