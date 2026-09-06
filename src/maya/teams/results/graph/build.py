"""
Compose Team 2 full graph: setup subgraph → execute subgraph (when not skipped).
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from maya.teams.results.graph.execute_build import build_execute_graph
from maya.teams.results.graph.setup_build import build_setup_graph
from maya.teams.results.graph.state import Team2GraphState
from maya.teams.results.mcp.fetch import ToolCaller


def _route_after_setup(state: Team2GraphState) -> str:
    """Skip execute when setup finished early (Team 1 had no papers)."""

    if state.get("phase") == "done":
        return END
    return "execute"


def build_team2_bundle(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    tool_caller: ToolCaller | None = None,
    llm_model: Any | None = None,
):
    """
    Build Team 2 setup, execute, and full graphs sharing one checkpointer.

    Returns:
        ``(full_graph, setup_graph, execute_graph)``
    """

    cp = checkpointer if checkpointer is not None else MemorySaver()

    setup = build_setup_graph().compile(checkpointer=cp)
    execute = build_execute_graph(
        tool_caller=tool_caller,
        llm_model=llm_model,
    ).compile(checkpointer=cp)

    workflow = StateGraph(Team2GraphState)
    workflow.add_node("setup", setup)
    workflow.add_node("execute", execute)

    workflow.add_edge(START, "setup")
    workflow.add_conditional_edges(
        "setup",
        _route_after_setup,
        ["execute", END],
    )
    workflow.add_edge("execute", END)

    full = workflow.compile(checkpointer=cp)
    return full, setup, execute


def build_team2_graph(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    tool_caller: ToolCaller | None = None,
    llm_model: Any | None = None,
):
    """
    Build and compile the full Team 2 LangGraph application.

    Requires a checkpointer (default ``MemorySaver``) so G3 ``interrupt`` works.

    Args:
        checkpointer: Persistence for thread resume after G3.
        tool_caller: Passed to Researcher nodes (for tests).
        llm_model: Passed to Researcher and Draft nodes (for tests).

    Returns:
        Compiled graph with ``invoke`` / ``stream`` and interrupt support.
    """

    full, _, _ = build_team2_bundle(
        checkpointer=checkpointer,
        tool_caller=tool_caller,
        llm_model=llm_model,
    )
    return full
