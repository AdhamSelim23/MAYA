"""
Setup subgraph: prompt handler → G1 → apply scheme → finalize → G2.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from maya.teams.research.graph.gates import gate_g1, gate_g2
from maya.teams.research.graph.state import Team1GraphState


def _prompt_handler_node(state: Team1GraphState) -> dict[str, object]:
    """Run LLM prompt handler and mark phase awaiting G1."""

    from maya.teams.research.agents.prompt_handler import run_prompt_handler

    update = run_prompt_handler(state)
    update["phase"] = "await_g1"
    return update


def _apply_scheme_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.apply_scheme import run_apply_extraction_scheme

    return run_apply_extraction_scheme(state)


def _finalize_node(state: Team1GraphState) -> dict[str, object]:
    from maya.teams.research.agents.finalize_setup import run_finalize_relevance_form

    return run_finalize_relevance_form(state)


def build_setup_graph():
    """
    Compile the setup subgraph (ends with ``phase=execute`` after G2).
    """

    workflow = StateGraph(Team1GraphState)
    workflow.add_node("prompt_handler", _prompt_handler_node)
    workflow.add_node("gate_g1", gate_g1)
    workflow.add_node("apply_scheme", _apply_scheme_node)
    workflow.add_node("finalize_relevance", _finalize_node)
    workflow.add_node("gate_g2", gate_g2)

    workflow.add_edge(START, "prompt_handler")
    workflow.add_edge("prompt_handler", "gate_g1")
    workflow.add_edge("gate_g1", "apply_scheme")
    workflow.add_edge("apply_scheme", "finalize_relevance")
    workflow.add_edge("finalize_relevance", "gate_g2")
    workflow.add_edge("gate_g2", END)

    return workflow
