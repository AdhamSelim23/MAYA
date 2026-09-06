"""
Execute subgraph: plan → parallel search → merge → parallel grade → parallel score → report.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from maya.teams.research.graph.state import Team1GraphState
from maya.teams.research.mcp.search import ToolCaller
from maya.teams.research.schemas.types import GradeTask, ScoreTask, SearchTask


def _plan_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.research_manager import run_research_manager_plan

    return run_research_manager_plan(state)


def _merge_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.merge_candidates import run_merge_candidates

    return run_merge_candidates(state)


def _grade_plan_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.grade_plan import run_grade_plan

    return run_grade_plan(state)


def _merge_graded_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.merge_graded import run_merge_graded

    return run_merge_graded(state)


def _score_plan_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.score_plan import run_score_plan

    return run_score_plan(state)


def _merge_scored_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.merge_scored import run_merge_scored

    return run_merge_scored(state)


def _ds_collector_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.ds_collector import run_ds_collector_plan

    return run_ds_collector_plan(state)


def _report_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.research_manager import run_research_manager_report

    return run_research_manager_report(state)


def _route_after_plan(state: Team1GraphState) -> list[Send] | str:
    """Fan out one Searcher invocation per ``search_task``, or skip to merge if none."""

    tasks: list[SearchTask] = state.get("search_tasks") or []
    if not tasks:
        return "merge_candidates"
    return [Send("searcher", {"search_task": task}) for task in tasks]


def _route_after_grade_plan(state: Team1GraphState) -> list[Send] | str:
    """Fan out one Grader per planned shard, or skip to merge when empty."""

    tasks: list[GradeTask] = state.get("grade_tasks") or []
    if not tasks:
        return "merge_graded"
    context = {
        "user_prompt": state.get("user_prompt") or "",
        "selected_variants": state.get("selected_variants") or [],
        "relevance_form": state.get("relevance_form"),
        "rq_type": state.get("rq_type"),
        "rq_facets": state.get("rq_facets"),
        "grader_count": state.get("grader_count") or len(tasks),
    }
    return [Send("grader", {"grader_task": task, **context}) for task in tasks]


def _route_after_score_plan(state: Team1GraphState) -> list[Send] | str:
    """Fan out one Scorer per planned shard, or skip to merge when empty."""

    tasks: list[ScoreTask] = state.get("score_tasks") or []
    if not tasks:
        return "merge_scored"
    context = {
        "relevance_form": state.get("relevance_form"),
        "tags": state.get("tags") or [],
        "extraction_scheme": state.get("extraction_scheme"),
        "scorer_count": state.get("scorer_count") or len(tasks),
    }
    return [Send("scorer", {"scorer_task": task, **context}) for task in tasks]


def _route_after_merge_scored(state: Team1GraphState) -> str:
    """Run deep search once after the initial scoring pass when enabled."""

    if state.get("deep_search_enabled") and not state.get("deep_search_completed"):
        return "ds_collector_plan"
    return "research_manager_report"


def _route_after_ds_collector(state: Team1GraphState) -> list[Send] | str:
    """Fan out reference Searcher tasks, or finish when none were found."""

    tasks: list[SearchTask] = state.get("search_tasks") or []
    if not tasks:
        return "research_manager_report"
    return [Send("searcher", {"search_task": task}) for task in tasks]


def build_execute_graph(*, tool_caller: ToolCaller | None = None):
    """
    Compile the execute subgraph.

    Args:
        tool_caller: Optional MCP mock/injection for tests.
    """

    def searcher_node(state: Team1GraphState) -> dict[str, object]:
        from maya.teams.research.agents.searcher import run_searcher

        return run_searcher(state, tool_caller=tool_caller)

    def grader_node(state: Team1GraphState) -> dict[str, object]:
        from maya.teams.research.agents.grader import run_grader

        return run_grader(state)

    def scorer_node(state: Team1GraphState) -> dict[str, object]:
        from maya.teams.research.agents.scorer import run_scorer

        return run_scorer(state)

    workflow = StateGraph(Team1GraphState)
    workflow.add_node("research_manager_plan", _plan_node)
    workflow.add_node("searcher", searcher_node)
    workflow.add_node("merge_candidates", _merge_node)
    workflow.add_node("grade_plan", _grade_plan_node)
    workflow.add_node("grader", grader_node)
    workflow.add_node("merge_graded", _merge_graded_node)
    workflow.add_node("score_plan", _score_plan_node)
    workflow.add_node("scorer", scorer_node)
    workflow.add_node("merge_scored", _merge_scored_node)
    workflow.add_node("ds_collector_plan", _ds_collector_node)
    workflow.add_node("research_manager_report", _report_node)

    workflow.add_edge(START, "research_manager_plan")
    workflow.add_conditional_edges(
        "research_manager_plan",
        _route_after_plan,
        ["searcher", "merge_candidates"],
    )
    workflow.add_edge("searcher", "merge_candidates")
    workflow.add_edge("merge_candidates", "grade_plan")
    workflow.add_conditional_edges(
        "grade_plan",
        _route_after_grade_plan,
        ["grader", "merge_graded"],
    )
    workflow.add_edge("grader", "merge_graded")
    workflow.add_edge("merge_graded", "score_plan")
    workflow.add_conditional_edges(
        "score_plan",
        _route_after_score_plan,
        ["scorer", "merge_scored"],
    )
    workflow.add_edge("scorer", "merge_scored")
    workflow.add_conditional_edges(
        "merge_scored",
        _route_after_merge_scored,
        ["ds_collector_plan", "research_manager_report"],
    )
    workflow.add_conditional_edges(
        "ds_collector_plan",
        _route_after_ds_collector,
        ["searcher", "research_manager_report"],
    )
    workflow.add_edge("research_manager_report", END)

    return workflow
