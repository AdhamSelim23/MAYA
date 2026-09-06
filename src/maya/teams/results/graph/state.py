"""
LangGraph state for Team 2 with reducers for parallel Researcher fan-in.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any

from typing_extensions import TypedDict

from maya.llm_usage import TokenUsageEvent
from maya.teams.research.schemas.types import ResearchReport, ScoredPaper
from maya.teams.results.schemas.types import (
    AnalysisTask,
    FailedAnalysisTask,
    FullPaperDocument,
    PaperAnalysis,
    ResultsReport,
    Team2Phase,
)

__all__ = ["Team2GraphState", "merge_fulltext_cache", "merge_paper_analyses_reducer"]


def merge_paper_analyses_reducer(
    left: list[PaperAnalysis] | None,
    right: list[PaperAnalysis] | None,
) -> list[PaperAnalysis]:
    """
    Merge parallel Researcher updates without duplicating ``candidate_id`` values.

    Later updates win (e.g. ``merge_analyses`` replacing the accumulated list).
    """

    by_id: dict[str, PaperAnalysis] = {}
    for item in list(left or []) + list(right or []):
        cid = (item.get("candidate_id") or "").strip()
        if cid:
            by_id[cid] = item
    return list(by_id.values())


def merge_fulltext_cache(
    left: dict[str, FullPaperDocument] | None,
    right: dict[str, FullPaperDocument] | None,
) -> dict[str, FullPaperDocument]:
    """Merge full-text cache maps (first key wins; ``None`` values evict keys)."""

    merged: dict[str, FullPaperDocument] = dict(left or {})
    for key, value in (right or {}).items():
        if value is None:
            merged.pop(key, None)
        elif key not in merged:
            merged[key] = value
    return merged


class Team2GraphState(TypedDict, total=False):
    """
    State schema passed to LangGraph ``StateGraph``.

    Lists with ``operator.add`` merge parallel Researcher updates.
    """

    phase: Team2Phase
    research_report: ResearchReport
    messages: list[Any]

    papers_offered: list[ScoredPaper]
    selected_candidate_ids: list[str]
    selected_papers: list[ScoredPaper]

    analysis_tasks: list[AnalysisTask]
    analysis_task: AnalysisTask
    researcher_count: int
    max_papers_to_analyze: int
    max_papers_per_task: int

    paper_analyses: Annotated[list[PaperAnalysis], merge_paper_analyses_reducer]
    fulltext_cache: Annotated[dict[str, FullPaperDocument], merge_fulltext_cache]
    user_upload_fulltext: Annotated[dict[str, FullPaperDocument], merge_fulltext_cache]
    user_upload_pdf_paths: dict[str, str]
    failed_tasks: Annotated[list[FailedAnalysisTask], operator.add]

    team_report: ResultsReport
    debug_include_fulltext: bool

    token_usage_events: Annotated[list[TokenUsageEvent], operator.add]
