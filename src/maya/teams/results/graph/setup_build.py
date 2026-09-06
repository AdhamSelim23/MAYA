"""
Setup subgraph: validate Team 1 report → G3 → selection applied.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from maya.teams.results.graph.gates import gate_g3
from maya.teams.results.graph.state import Team2GraphState


def _validate_node(state: Team2GraphState) -> dict[str, object]:
    from maya.teams.results.agents.validate_setup import run_validate_setup

    return run_validate_setup(state)


def _route_after_validate(state: Team2GraphState) -> str:
    """Skip G3 when Team 1 had no papers (already ``done`` with skipped report)."""

    if state.get("phase") == "done":
        return END
    return "gate_g3"


def build_setup_graph():
    """
    Compile the setup subgraph.

    Ends with ``phase=execute`` after G3, or ``phase=done`` when skipped.
    """

    workflow = StateGraph(Team2GraphState)
    workflow.add_node("validate_setup", _validate_node)
    workflow.add_node("gate_g3", gate_g3)

    workflow.add_edge(START, "validate_setup")
    workflow.add_conditional_edges(
        "validate_setup",
        _route_after_validate,
        ["gate_g3", END],
    )
    workflow.add_edge("gate_g3", END)

    return workflow
