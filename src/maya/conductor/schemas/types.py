"""
Typed data contracts for the Conductor.

See ``docs/conductor-memory-phase1-architecture.md`` sections B and C.
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from typing_extensions import TypedDict

from maya.llm_usage import TokenUsageSummary
from maya.memory.schemas.types import MemoryContext
from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.schemas.types import ResultsReport

ConductorPhase = Literal[
    "planning",
    "team1",
    "team2",
    "await_g_confirm",
    "done",
    "failed",
]

MacroPlanTeam = Literal["team1", "team2", "memory", "conductor"]
MacroPlanStepStatus = Literal[
    "pending", "running", "completed", "skipped", "failed"
]

InterruptKind = Literal["g1", "g2", "g3", "g_confirm"]


class MacroPlanStep(TypedDict, total=False):
    """One row in the deterministic macro plan."""

    step_id: str
    team: MacroPlanTeam
    action: str
    status: MacroPlanStepStatus
    reason: NotRequired[str]


class MacroPlan(TypedDict):
    """Deterministic plan for a Conductor run."""

    plan_id: str
    thread_id: str
    user_prompt: str
    steps: list[MacroPlanStep]
    team2_enabled: bool


class ConductorInterrupt(TypedDict):
    """Proxy interrupt forwarded to the user."""

    kind: InterruptKind
    team: Literal["team1", "team2", "conductor"]
    payload: dict[str, Any]


class G_confirmResumePayload(TypedDict, total=False):
    """User resume at G_confirm (Phase C5)."""

    confirmed: bool
    storage_mode: Literal["full", "compact"]
    include_results_report: bool
    include_research_report: bool
    thread_id: str


class MemoryRecordPreview(TypedDict, total=False):
    """Preview shown before G_confirm (Phase C5)."""

    thread_id: str
    run_id: str
    user_prompt: str
    will_store: dict[str, Any]
    storage_mode_default: Literal["full", "compact"]


class SearchMissionProgress(TypedDict, total=False):
    """One planned Searcher mission exposed to the GUI."""

    task_id: str
    goal: str
    query: str
    variant_label: str
    tag_labels: list[str]
    anchor_tag_labels: list[str]
    angle_tag_labels: list[str]
    status: Literal["pending", "running", "completed"]
    papers_found: int


class RunProgress(TypedDict, total=False):
    """Live status for the Conductor GUI (polled while ``job_running``)."""

    team: Literal["conductor", "team1", "team2"]
    agent_id: str
    agent_label: str
    detail: str
    updated_at: str
    search_tasks_planned: int
    searcher_count: int
    search_tasks_completed: int
    search_missions: list[SearchMissionProgress]
    papers_retrieved: int
    papers_after_dedupe: int
    papers_graded_kept: int
    papers_scored: int
    grader_count: int
    graders_completed: int
    grader_batches_total: int
    grader_batches_done: int
    scorer_count: int
    scorers_completed: int
    scorer_batches_total: int
    scorer_batches_done: int
    analysis_tasks_planned: int
    researchers_completed: int
    papers_analyzed: int
    search_diagnostics: list[dict[str, Any]]


class RunSummary(TypedDict, total=False):
    """Terminal summary for the user."""

    thread_id: str
    run_id: str
    user_prompt: str
    research_status: str | None
    results_status: str | None
    memory_stored: bool
    top_papers: list[dict[str, Any]]
    ranked_count: int
    notes: str


class ConductorState(TypedDict, total=False):
    """Imperative orchestrator state (not LangGraph)."""

    phase: ConductorPhase
    thread_id: str
    run_id: str
    user_prompt: str
    macro_plan: MacroPlan
    memory_context: MemoryContext
    memory_preview: MemoryRecordPreview
    research_report: ResearchReport | None
    results_report: ResultsReport | None
    pending_interrupt: ConductorInterrupt | None
    team1_checkpoint_id: str
    team2_checkpoint_id: str
    run_summary: RunSummary
    token_usage: TokenUsageSummary
    error: str | None
    deep_search_enabled: bool
    search_started_at: float
    search_elapsed_sec: float
    team2_started_at: float
    results_team_elapsed_sec: float
    run_elapsed_sec: float
