"""
Compose Team 1 full graph: setup subgraph → execute subgraph.
"""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from maya.teams.research.graph.execute_build import build_execute_graph
from maya.teams.research.graph.setup_build import build_setup_graph
from maya.teams.research.graph.state import Team1GraphState
from maya.teams.research.mcp.search import ToolCaller


def build_team1_bundle(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    tool_caller: ToolCaller | None = None,
):
    """
    Build Team 1 setup, execute, and full graphs sharing one checkpointer.

    Returns:
        ``(full_graph, setup_graph, execute_graph)``
    """

    cp = checkpointer if checkpointer is not None else MemorySaver()

    setup = build_setup_graph().compile(checkpointer=cp)
    execute = build_execute_graph(tool_caller=tool_caller).compile(checkpointer=cp)

    workflow = StateGraph(Team1GraphState)
    workflow.add_node("setup", setup)
    workflow.add_node("execute", execute)

    workflow.add_edge(START, "setup")
    workflow.add_edge("setup", "execute")
    workflow.add_edge("execute", END)

    full = workflow.compile(checkpointer=cp)
    return full, setup, execute


def build_team1_graph(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    tool_caller: ToolCaller | None = None,
):
    """
    Build and compile the full Team 1 LangGraph application.

    Requires a checkpointer (default ``MemorySaver``) so G1/G2 ``interrupt`` works.

    Args:
        checkpointer: Persistence for thread resume after human gates.
        tool_caller: Passed to Searcher nodes (for tests).

    Returns:
        Compiled graph with ``invoke`` / ``stream`` and interrupt support.
    """

    full, _, _ = build_team1_bundle(
        checkpointer=checkpointer,
        tool_caller=tool_caller,
    )
    return full
