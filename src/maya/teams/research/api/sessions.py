"""
In-memory research sessions for the web GUI.

Each session maps to one LangGraph checkpoint thread.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from maya.teams.research.cli_io import extract_interrupt_value
from maya.teams.research.graph.build import build_team1_graph
from maya.teams.research.run import EXAMPLE_EXTRACTION_SCHEME
from maya.teams.research.validation import validate_g2_resume

# One shared checkpointer; threads are isolated by thread_id.
_CHECKPOINTER = MemorySaver()
_SESSIONS: dict[str, ResearchSession] = {}


@dataclass
class ResearchSession:
    """Server-side handle for one user run."""

    session_id: str
    graph: Any
    config: dict[str, Any]


def _config(session_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": session_id}}


def start_research(user_prompt: str) -> dict[str, Any]:
    """
    Start a new run until the G1 human gate.

    Returns step ``g1`` with interrupt payload for the UI.
    """

    prompt = user_prompt.strip()
    if not prompt:
        raise ValueError("Please enter a research question.")

    session_id = uuid.uuid4().hex
    graph = build_team1_graph(checkpointer=_CHECKPOINTER)
    config = _config(session_id)

    result = graph.invoke({"user_prompt": prompt, "phase": "setup"}, config)
    interrupt = extract_interrupt_value(result)
    if not interrupt or interrupt.get("kind") != "g1":
        raise RuntimeError(
            "Expected G1 interrupt; check OPENAI_BASE_URL, OPENAI_MODEL, and logs."
        )

    _SESSIONS[session_id] = ResearchSession(
        session_id=session_id,
        graph=graph,
        config=config,
    )

    return {
        "session_id": session_id,
        "step": "g1",
        "g1": interrupt,
        "example_extraction_scheme": EXAMPLE_EXTRACTION_SCHEME,
    }


def submit_g1(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Resume after G1; returns step ``g2`` with relevance form draft."""

    session = _get_session(session_id)
    state_variants = _state_variants(session)

    # Build typed G1 payload from UI body.
    g1 = {
        "confirmed": True,
        "selected_variant_ids": payload.get("selected_variant_ids") or [],
        "tags": payload.get("tags") or [],
        "extraction_scheme": payload.get("extraction_scheme")
        or EXAMPLE_EXTRACTION_SCHEME,
    }
    if payload.get("prompt_variants") is not None:
        g1["prompt_variants"] = payload["prompt_variants"]

    from maya.teams.research.validation import validate_g1_resume

    validate_g1_resume(g1, state_variants)

    result = session.graph.invoke(Command(resume=g1), session.config)
    interrupt = extract_interrupt_value(result)
    if not interrupt or interrupt.get("kind") != "g2":
        raise RuntimeError("Expected G2 interrupt after G1.")

    return {
        "session_id": session_id,
        "step": "g2",
        "g2": interrupt,
    }


def submit_g2(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Resume after G2; runs search, grade, score, and returns the report."""

    session = _get_session(session_id)
    g2 = {"relevance_form": payload.get("relevance_form")}
    validate_g2_resume(g2)

    result = session.graph.invoke(Command(resume=g2), session.config)
    report = result.get("team_report")
    if not report:
        raise RuntimeError("Run finished without a research report.")

    # Drop session after success to limit memory use.
    _SESSIONS.pop(session_id, None)

    return {
        "session_id": session_id,
        "step": "done",
        "phase": result.get("phase"),
        "report": report,
    }


def _get_session(session_id: str) -> ResearchSession:
    session = _SESSIONS.get(session_id)
    if not session:
        raise ValueError("Session not found. Start a new search from step 1.")
    return session


def _state_variants(session: ResearchSession) -> list[dict[str, Any]]:
    state = session.graph.get_state(session.config)
    values = state.values if state else {}
    return values.get("prompt_variants") or []
