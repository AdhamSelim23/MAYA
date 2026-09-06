"""
In-memory results sessions for the web GUI.

Each session maps to one LangGraph checkpoint thread.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.agents.results_manager import build_skipped_results_report
from maya.teams.results.cli_io import extract_interrupt_value
from maya.teams.results.graph.build import build_team2_graph
from maya.teams.results.validation import (
    should_skip_team2_setup,
    validate_g3_resume,
    validate_research_report,
)

_CHECKPOINTER = MemorySaver()
_SESSIONS: dict[str, ResultsSession] = {}


@dataclass
class ResultsSession:
    """Server-side handle for one Team 2 run."""

    session_id: str
    graph: Any
    config: dict[str, Any]
    research_report: ResearchReport


def _config(session_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": session_id}}


def start_results(research_report: dict[str, Any]) -> dict[str, Any]:
    """
    Start a new run until the G3 gate (or immediate skip).

    Returns step ``g3`` with papers offered, or ``skipped`` with report.
    """

    validate_research_report(research_report)  # type: ignore[arg-type]
    report: ResearchReport = research_report  # type: ignore[assignment]

    session_id = uuid.uuid4().hex
    graph = build_team2_graph(checkpointer=_CHECKPOINTER)
    config = _config(session_id)

    result = graph.invoke(
        {"research_report": report, "phase": "prepare"},
        config,
    )

    if should_skip_team2_setup(report) or (
        result.get("phase") == "done" and result.get("team_report")
    ):
        team_report = result.get("team_report") or build_skipped_results_report(report)
        return {
            "session_id": session_id,
            "step": "skipped",
            "report": team_report,
            "message": "Team 1 had no papers to analyze.",
        }

    interrupt = extract_interrupt_value(result)
    if not interrupt or interrupt.get("kind") != "g3":
        raise RuntimeError(
            "Expected G3 interrupt; check research_report and server logs."
        )

    _SESSIONS[session_id] = ResultsSession(
        session_id=session_id,
        graph=graph,
        config=config,
        research_report=report,
    )

    return {
        "session_id": session_id,
        "step": "g3",
        "g3": interrupt,
        "source_status": report.get("status"),
        "papers_offered_count": len(interrupt.get("papers_offered") or []),
    }


def submit_g3(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Resume after G3; runs analysis and returns ``ResultsReport``."""

    session = _get_session(session_id)
    offered = _papers_offered(session)

    g3 = {
        "confirmed": True,
        "selected_candidate_ids": payload.get("selected_candidate_ids") or [],
    }
    validate_g3_resume(
        g3,
        offered,
        research_report=session.research_report,
    )

    result = session.graph.invoke(Command(resume=g3), session.config)
    report = result.get("team_report")
    if not report:
        raise RuntimeError("Run finished without a results report.")

    _SESSIONS.pop(session_id, None)

    return {
        "session_id": session_id,
        "step": "done",
        "phase": result.get("phase"),
        "report": report,
    }


def _get_session(session_id: str) -> ResultsSession:
    session = _SESSIONS.get(session_id)
    if not session:
        raise ValueError("Session not found. Start a new run from step 1.")
    return session


def _papers_offered(session: ResultsSession) -> list[dict[str, Any]]:
    state = session.graph.get_state(session.config)
    values = state.values if state else {}
    offered = values.get("papers_offered")
    if offered:
        return offered
    return session.research_report.get("papers") or []
