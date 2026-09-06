"""
LangGraph state for Team 1 with reducers for parallel search fan-in.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any

from typing_extensions import TypedDict

from maya.llm_usage import TokenUsageEvent
from maya.teams.research.mcp.diagnostics import McpSearchDiagnostic
from maya.teams.research.schemas.types import (
    ExtractionScheme,
    FailedTask,
    GradeTask,
    GradedPaper,
    PaperCandidate,
    PromptVariant,
    RelevanceForm,
    ResearchReport,
    ScoreTask,
    ScoredPaper,
    SearchTask,
    Tag,
    Team1Phase,
)

# Re-export schema types used in graph definitions.
__all__ = ["Team1GraphState"]


class Team1GraphState(TypedDict, total=False):
    """
    State schema passed to LangGraph ``StateGraph``.

    Lists marked with ``operator.add`` merge updates from parallel Searcher nodes.
    Other fields are replaced by the latest node output.
    """

    phase: Team1Phase
    user_prompt: str
    messages: list[Any]

    prompt_variants: list[PromptVariant]
    selected_variant_ids: list[str]
    selected_variants: list[PromptVariant]
    tags: list[Tag]
    extraction_scheme: ExtractionScheme
    relevance_form_draft: RelevanceForm
    relevance_form: RelevanceForm

    search_tasks: list[SearchTask]
    search_task: SearchTask
    searcher_count: int
    max_results_per_task: int

    grade_tasks: list[GradeTask]
    grader_task: GradeTask
    grader_count: int
    grader_batches_total: int
    grader_batches_done: int
    graders_completed: int

    score_tasks: list[ScoreTask]
    scorer_task: ScoreTask
    scorer_count: int
    scorer_batches_total: int
    scorer_batches_done: int
    scorers_completed: int

    # Fan-in from parallel searchers; deduped into ``candidates`` at merge node.
    raw_candidates: Annotated[list[PaperCandidate], operator.add]
    candidates: list[PaperCandidate]
    candidates_retrieved_count: int

    raw_graded_kept: Annotated[list[GradedPaper], operator.add]
    raw_rejected: Annotated[list[GradedPaper], operator.add]
    rejected: list[GradedPaper]
    graded_kept: list[GradedPaper]

    raw_scored: Annotated[list[ScoredPaper], operator.add]
    scored: list[ScoredPaper]
    team_report: ResearchReport

    failed_tasks: Annotated[list[FailedTask], operator.add]
    search_diagnostics: Annotated[list[McpSearchDiagnostic], operator.add]

    token_usage_events: Annotated[list[TokenUsageEvent], operator.add]

    deep_search_enabled: bool
    deep_search_refs_per_paper: int
    deep_search_completed: bool
    deep_search_round: bool
    prior_scored: list[ScoredPaper]
    prior_graded_kept: list[GradedPaper]
    prior_rejected: list[GradedPaper]
