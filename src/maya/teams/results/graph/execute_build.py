"""
Execute subgraph: plan → parallel researcher → merge → draft report.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from maya.config import alpha_sequential_fulltext
from maya.teams.results.graph.state import Team2GraphState
from maya.teams.results.mcp.fetch import ToolCaller
from maya.teams.results.schemas.types import AnalysisTask


def _plan_node(state: Team2GraphState) -> dict[str, object]:
    from maya.teams.results.agents.results_manager import run_results_manager_plan

    return run_results_manager_plan(state)


def _merge_node(state: Team2GraphState) -> dict[str, object]:
    from maya.teams.results.agents.merge_analyses import run_merge_analyses

    return run_merge_analyses(state)


def _route_after_plan(state: Team2GraphState) -> list[Send] | str:
    """
    Fan out one Researcher per ``analysis_task``, or skip to merge if none.
    """

    tasks: list[AnalysisTask] = state.get("analysis_tasks") or []
    if not tasks:
        return "merge_analyses"
    if alpha_sequential_fulltext():
        return "researcher_sequential"
    # Include parent context — Send payloads may not inherit full checkpoint state.
    context = {
        "selected_papers": state.get("selected_papers") or [],
        "research_report": state.get("research_report"),
    }
    uploads = {
        key: state.get(key) or {} for key in ("user_upload_fulltext", "user_upload_pdf_paths")
    }

    def for_task(task: AnalysisTask) -> dict[str, Any]:
        """Uploaded papers of this task only: their text can be large."""

        return {
            key: {cid: items[cid] for cid in task["candidate_ids"] if cid in items}
            for key, items in uploads.items()
        }

    return [
        Send("researcher", {"analysis_task": task, **context, **for_task(task)}) for task in tasks
    ]


def build_execute_graph(
    *,
    tool_caller: ToolCaller | None = None,
    llm_model: Any | None = None,
):
    """
    Compile the execute subgraph.

    Args:
        tool_caller: Optional MCP mock for tests.
        llm_model: Optional fake LLM for Researcher and Draft nodes.
    """

    def researcher_node(state: Team2GraphState) -> dict[str, object]:
        from maya.teams.results.agents.researcher import run_researcher

        return run_researcher(
            state,
            tool_caller=tool_caller,
            model=llm_model,
        )

    def researcher_sequential_node(state: Team2GraphState) -> dict[str, object]:
        from maya.teams.results.agents.researcher import run_researcher_sequential

        return run_researcher_sequential(
            state,
            tool_caller=tool_caller,
            model=llm_model,
        )

    def draft_node(state: Team2GraphState) -> dict[str, object]:
        from maya.teams.results.agents.draft_generator import run_draft_generator

        return run_draft_generator(state, model=llm_model)

    workflow = StateGraph(Team2GraphState)
    workflow.add_node("results_manager_plan", _plan_node)
    workflow.add_node("researcher", researcher_node)
    workflow.add_node("researcher_sequential", researcher_sequential_node)
    workflow.add_node("merge_analyses", _merge_node)
    workflow.add_node("draft_generator", draft_node)

    workflow.add_edge(START, "results_manager_plan")
    workflow.add_conditional_edges(
        "results_manager_plan",
        _route_after_plan,
        ["researcher", "researcher_sequential", "merge_analyses"],
    )
    workflow.add_edge("researcher", "merge_analyses")
    workflow.add_edge("researcher_sequential", "merge_analyses")
    workflow.add_edge("merge_analyses", "draft_generator")
    workflow.add_edge("draft_generator", END)

    return workflow
