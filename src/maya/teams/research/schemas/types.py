"""
Typed data contracts for Team 1 (Research).

These match ``docs/team1-research-phase1-architecture.md`` sections B and C.
All structures are JSON-friendly dict shapes (TypedDict).
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from typing_extensions import TypedDict

# --- Phase control ---

Team1Phase = Literal["setup", "await_g1", "await_g2", "execute", "done"]

# --- Setup artifacts ---


class PromptVariant(TypedDict):
    """One interpretation of the user's research ask."""

    id: str
    label: str
    interpretation_text: str


class Tag(TypedDict):
    """Label for search and for attaching to papers later."""

    id: str
    label: str
    description: str
    search_terms: list[str]
    maps_to_field: NotRequired[str | None]


ExtractionFieldType = Literal["string", "number", "enum", "list[str]"]


class ExtractionField(TypedDict):
    """Single field in the user-provided extraction scheme."""

    key: str
    label: str
    type: ExtractionFieldType
    required: bool
    enum_values: NotRequired[list[str] | None]


class ExtractionScheme(TypedDict):
    """Fixed schema from the user at G1; Scorer fills ``extracted`` per field."""

    version: str
    fields: list[ExtractionField]


class RelevanceCriterion(TypedDict):
    """One row in the relevance rubric (G2-editable)."""

    id: str
    name: str
    description: str
    weight: float
    scoring_guide: str


class RelevanceForm(TypedDict):
    """Rubric for Scorer; weights should sum to 1.0."""

    criteria: list[RelevanceCriterion]
    total_score_formula: str


# --- Execute pipeline ---


class SearchTask(TypedDict):
    """One MCP search invocation planned by the Research Manager."""

    task_id: str
    tag_ids: list[str]
    query: str
    arxiv_search_query: NotRequired[str]
    limit: int
    mcp_tool: str
    mcp_args: dict[str, Any]
    variant_id: NotRequired[str | None]
    variant_label: NotRequired[str]
    tag_labels: NotRequired[list[str]]
    anchor_tag_ids: NotRequired[list[str]]
    angle_tag_ids: NotRequired[list[str]]
    anchor_tag_labels: NotRequired[list[str]]
    angle_tag_labels: NotRequired[list[str]]
    search_terms: NotRequired[list[str]]
    goal: NotRequired[str]
    search_strategy: NotRequired[str]
    deep_search_source_title: NotRequired[str]
    deep_search_source_candidate_id: NotRequired[str]
    deep_search_parent_citation_count: NotRequired[int]
    deep_search_parent_influential: NotRequired[bool]


class GradeTask(TypedDict):
    """One parallel Grader worker shard."""

    task_id: str
    worker_index: int
    candidates: list["PaperCandidate"]
    paper_count: int


class ScoreTask(TypedDict):
    """One parallel Scorer worker shard."""

    task_id: str
    worker_index: int
    graded_kept: list["GradedPaper"]
    paper_count: int


class PaperCandidate(TypedDict):
    """Canonical paper record (mapped from MCP in Phase 3)."""

    candidate_id: str
    title: str
    abstract: str
    source_db: str
    found_by_task_id: str
    year: NotRequired[int | None]
    authors: NotRequired[list[str]]
    doi: NotRequired[str | None]
    url: NotRequired[str | None]
    raw_source_id: NotRequired[str | None]
    tag_ids: NotRequired[list[str]]
    deep_search_source_title: NotRequired[str]
    deep_search_source_candidate_id: NotRequired[str]
    deep_search_parent_citation_count: NotRequired[int]
    deep_search_parent_influential: NotRequired[bool]


GraderDecision = Literal["keep", "reject"]
GraderTier = Literal["core", "peripheral", "reject"]
RqType = Literal["mapping", "causal", "methodological", "descriptive"]


class RqFacet(TypedDict):
    """One interpretable facet of the user's research question."""

    id: str
    label: str
    description: str


class GradedPaper(TypedDict):
    """Output from Grader for one candidate."""

    candidate: PaperCandidate
    decision: GraderDecision
    grader_reason: str
    grader_tier: NotRequired[GraderTier]
    matched_facets: NotRequired[list[str]]
    failed_facets: NotRequired[list[str]]


class ScoredPaper(TypedDict):
    """Output from Scorer for one kept paper."""

    candidate: PaperCandidate
    relevance_score: float
    criterion_scores: dict[str, float]
    tag_ids: list[str]
    extracted: dict[str, Any]
    scorer_rationale: str


class FailedTask(TypedDict):
    """One Searcher task that failed (MCP error, etc.)."""

    task_id: str
    error: str
    retryable: bool


ResearchReportStatus = Literal["ok", "no_results", "partial"]


class ResearchReportStats(TypedDict, total=False):
    """Counts for Conductor / debugging."""

    search_tasks_planned: int
    search_tasks_failed: int
    candidates_retrieved: int
    candidates_after_dedupe: int
    graded_kept: int
    graded_rejected: int
    scored_count: int
    # Degraded outcomes from LLM JSON-parse failures (data quality signal).
    grader_json_fallbacks: int
    scorer_json_fallbacks: int


class RetrievedPaperEntry(TypedDict, total=False):
    """One arXiv candidate with grader/scorer metadata for the GUI."""

    candidate: PaperCandidate
    grader_decision: Literal["keep", "reject", "not_graded"]
    grader_reason: str
    grader_tier: NotRequired[GraderTier]
    matched_facets: NotRequired[list[str]]
    failed_facets: NotRequired[list[str]]
    relevance_score: float | None
    scorer_rationale: str


class ResearchReport(TypedDict, total=False):
    """Structured handoff from Team 1 to Conductor."""

    status: ResearchReportStatus
    user_prompt: str
    selected_variant_ids: list[str]
    tags: list[Tag]
    extraction_scheme: ExtractionScheme
    relevance_form: RelevanceForm
    papers: list[ScoredPaper]
    retrieved_papers: list[RetrievedPaperEntry]
    rejected_papers: NotRequired[list[RetrievedPaperEntry]]
    stats: ResearchReportStats
    failed_tasks: list[FailedTask]
    notes_for_conductor: str
    search_diagnostics: list[dict[str, Any]]


# --- Human-in-the-loop resume payloads ---


class G1ResumePayload(TypedDict):
    """User input after G1 interrupt."""

    confirmed: bool
    selected_variant_ids: list[str]
    tags: list[Tag]
    extraction_scheme: ExtractionScheme
    prompt_variants: NotRequired[list[PromptVariant]]


class G2ResumePayload(TypedDict):
    """User input after G2 interrupt."""

    relevance_form: RelevanceForm


# --- LangGraph state ---


class Team1State(TypedDict, total=False):
    """
    Shared state for Team 1 graph.

    ``total=False`` so early phases only set the fields they need.
    """

    phase: Team1Phase
    user_prompt: str
    messages: list[Any]  # langchain BaseMessage in graph phase; Any keeps Phase 2 light
    prompt_variants: list[PromptVariant]
    selected_variant_ids: list[str]
    selected_variants: list[PromptVariant]
    tags: list[Tag]
    extraction_scheme: ExtractionScheme
    relevance_form_draft: RelevanceForm
    relevance_form: RelevanceForm
    rq_type: str
    rq_facets: list[RqFacet]
    search_tasks: list[SearchTask]
    search_task: SearchTask
    searcher_count: int
    grade_tasks: list[GradeTask]
    grader_task: GradeTask
    grader_count: int
    score_tasks: list[ScoreTask]
    scorer_task: ScoreTask
    scorer_count: int
    raw_candidates: list[PaperCandidate]
    candidates: list[PaperCandidate]
    candidates_retrieved_count: int
    raw_graded_kept: list[GradedPaper]
    raw_rejected: list[GradedPaper]
    rejected: list[GradedPaper]
    graded_kept: list[GradedPaper]
    raw_scored: list[ScoredPaper]
    scored: list[ScoredPaper]
    failed_tasks: list[FailedTask]
    search_diagnostics: list[dict[str, Any]]
    team_report: ResearchReport
    max_results_per_task: int
    deep_search_enabled: bool
    deep_search_refs_per_paper: int
    deep_search_completed: bool
    deep_search_round: bool
    prior_scored: list[ScoredPaper]
    prior_graded_kept: list[GradedPaper]
    prior_rejected: list[GradedPaper]


def derive_selected_variants(
    prompt_variants: list[PromptVariant],
    selected_variant_ids: list[str],
) -> list[PromptVariant]:
    """
    Build the list of variants the user chose at G1.

    Preserves the order of ``prompt_variants``, not the order of selected ids.
    """

    chosen = set(selected_variant_ids)
    return [v for v in prompt_variants if v["id"] in chosen]
