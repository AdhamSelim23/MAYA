"""
Typed data contracts for Team 2 (Results).

These match ``docs/team2-results-phase1-architecture.md`` sections B and C.
Team 1 types are imported for handoff; Team 2-only shapes are defined here.
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from typing_extensions import TypedDict

from maya.teams.research.schemas.types import (
    ResearchReport,
    ResearchReportStatus,
    ScoredPaper,
)

# --- Phase control ---

Team2Phase = Literal["prepare", "await_g3", "execute", "done"]

# --- Full text ---


class PaperSection(TypedDict):
    """One chunk of a paper's full text."""

    section_id: str
    title: str
    text: str
    order: int


class FullPaperDocument(TypedDict):
    """Normalized full text for one paper (MCP mapper output)."""

    candidate_id: str
    title: str
    source: str
    sections: list[PaperSection]
    plain_text: NotRequired[str | None]
    fetch_error: NotRequired[str | None]


# --- Highlights ---


class HighlightSpan(TypedDict):
    """One validated highlighted passage."""

    highlight_id: str
    section_id: str
    quote: str
    what_it_is: str
    why_relevant: str
    confidence: NotRequired[float]


class HighlightInputItem(TypedDict):
    """Single highlight proposed by the Researcher LLM (pre-validation)."""

    section_id: str
    quote: str
    what_it_is: str
    why_relevant: str


class HighlightRecordInput(TypedDict):
    """Argument shape for the ``highlight_sections`` tool."""

    candidate_id: str
    highlights: list[HighlightInputItem]


# --- Execute pipeline ---

PaperAnalysisStatus = Literal["ok", "partial", "failed"]


FulltextAccess = Literal[
    "full_pdf",
    "user_upload",
    "abstract_only",
    "pdf_download_failed",
    "text_extraction_failed",
    "upload_missing",
]


class PaperAnalysis(TypedDict):
    """Researcher output for one paper."""

    candidate_id: str
    scored_paper: ScoredPaper
    highlights: list[HighlightSpan]
    executive_summary: str
    sections_read: list[str]
    analysis_status: PaperAnalysisStatus
    fulltext_access: NotRequired[FulltextAccess]
    fetch_error: NotRequired[str | None]
    error: NotRequired[str | None]


class AnalysisTask(TypedDict):
    """One parallel Researcher invocation planned by the Results Manager."""

    task_id: str
    candidate_ids: list[str]
    paper_count: int
    focus_note: NotRequired[str]


class FailedAnalysisTask(TypedDict):
    """One failed analysis task or paper fetch."""

    task_id: str
    error: str
    retryable: bool
    candidate_id: NotRequired[str | None]


# --- Team 2 report ---

ResultsReportStatus = Literal["ok", "partial", "no_papers", "skipped"]


class RankedPaperEntry(TypedDict):
    """One row in the Draft generator's ranked list."""

    rank: int
    candidate_id: str
    title: str
    brief_descriptor: str
    rank_reason: str
    team1_relevance_score: float
    results_rank_score: float
    highlight_count: int
    fulltext_access: NotRequired[FulltextAccess]
    analysis_status: NotRequired[PaperAnalysisStatus]
    no_highlights_reason: NotRequired[str | None]


class PaperAnalysisSummary(TypedDict):
    """Compact per-paper summary inside ``ResultsReport``."""

    candidate_id: str
    executive_summary: str
    highlight_count: int


class PaperViewSection(TypedDict):
    """One section of full text plus highlights for the GUI reader."""

    section_id: str
    title: str
    text: str
    order: int
    highlights: list[HighlightSpan]


class PaperViewEntry(TypedDict):
    """Full paper view for the Conductor GUI (sections + highlights + PDF)."""

    candidate_id: str
    title: str
    executive_summary: str
    analysis_status: PaperAnalysisStatus
    sections: list[PaperViewSection]
    highlights: list[HighlightSpan]
    pdf_url: NotRequired[str | None]
    pdf_source: NotRequired[str | None]
    doi: NotRequired[str | None]
    url: NotRequired[str | None]
    source_db: NotRequired[str | None]
    raw_source_id: NotRequired[str | None]
    fulltext_access: NotRequired[FulltextAccess]
    no_highlights_reason: NotRequired[str | None]
    fetch_error: NotRequired[str | None]
    error: NotRequired[str | None]


class ResultsReportStats(TypedDict):
    """Counts for Conductor / debugging."""

    papers_offered: int
    papers_selected: int
    analysis_tasks_planned: int
    analysis_tasks_failed: int
    papers_analyzed_ok: int
    papers_analyzed_partial: int
    papers_analyzed_failed: int
    total_highlights: int


class ResultsReport(TypedDict):
    """Structured handoff from Team 2 to Conductor."""

    status: ResultsReportStatus
    user_prompt: str
    source_research_status: ResearchReportStatus
    selected_candidate_ids: list[str]
    papers_analyzed_count: int
    ranked_papers: list[RankedPaperEntry]
    draft_markdown: str
    paper_analyses_summary: list[PaperAnalysisSummary]
    paper_views: NotRequired[list[PaperViewEntry]]
    stats: ResultsReportStats
    failed_tasks: list[FailedAnalysisTask]
    notes_for_conductor: str
    incremental: NotRequired[bool]


# --- Human-in-the-loop resume payloads ---


class G3ResumePayload(TypedDict):
    """User input after G3 interrupt (paper selection)."""

    confirmed: bool
    selected_candidate_ids: list[str]
    upload_scored_papers: NotRequired[list[ScoredPaper]]
    user_upload_fulltext: NotRequired[dict[str, FullPaperDocument]]
    user_upload_pdf_paths: NotRequired[dict[str, str]]


# --- LangGraph state ---


class Team2State(TypedDict, total=False):
    """
    Shared state for Team 2 graph.

    ``total=False`` so early phases only set the fields they need.
    """

    phase: Team2Phase
    research_report: ResearchReport
    papers_offered: list[ScoredPaper]
    selected_candidate_ids: list[str]
    selected_papers: list[ScoredPaper]
    analysis_tasks: list[AnalysisTask]
    analysis_task: AnalysisTask
    researcher_count: int
    paper_analyses: list[PaperAnalysis]
    fulltext_cache: dict[str, FullPaperDocument]
    failed_tasks: list[FailedAnalysisTask]
    team_report: ResultsReport
    max_papers_to_analyze: int
    max_papers_per_task: int
    debug_include_fulltext: bool
    user_upload_fulltext: dict[str, FullPaperDocument]
    user_upload_pdf_paths: dict[str, str]
    messages: list[Any]


def derive_selected_papers(
    papers: list[ScoredPaper],
    selected_candidate_ids: list[str],
) -> list[ScoredPaper]:
    """
    Build ``selected_papers`` in G3 resume order.

    Preserves the order of ``selected_candidate_ids``, not Team 1 sort order.
    """

    by_id = {p["candidate"]["candidate_id"]: p for p in papers}
    selected: list[ScoredPaper] = []
    for cid in selected_candidate_ids:
        paper = by_id.get(cid)
        if paper is not None:
            selected.append(paper)
    return selected


def sort_papers_by_relevance(papers: list[ScoredPaper]) -> list[ScoredPaper]:
    """Return papers sorted by ``relevance_score`` descending."""

    return sorted(
        papers,
        key=lambda p: float(p.get("relevance_score", 0.0)),
        reverse=True,
    )
