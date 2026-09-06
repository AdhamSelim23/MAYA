"""
Deterministic macro plan for Conductor runs (no LLM planner).
"""

from __future__ import annotations

import uuid

from maya.memory.schemas.types import MemoryContext
from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.validation import should_skip_team2_setup

from maya.conductor.schemas.types import MacroPlan, MacroPlanStep


def _step(
    step_id: str,
    team: str,
    action: str,
    *,
    status: str = "pending",
    reason: str | None = None,
) -> MacroPlanStep:
    row: MacroPlanStep = {
        "step_id": step_id,
        "team": team,  # type: ignore[typeddict-item]
        "action": action,
        "status": status,  # type: ignore[typeddict-item]
    }
    if reason:
        row["reason"] = reason
    return row


def build_macro_plan(
    *,
    user_prompt: str,
    thread_id: str,
    run_id: str | None = None,
    memory_context: MemoryContext | None = None,
) -> MacroPlan:
    """
    Build the default macro plan for a new run.

    ``memory_retrieve`` is marked completed when ``memory_context`` is supplied;
    otherwise left pending (Conductor may skip until Phase C5).
    """

    rid = run_id or uuid.uuid4().hex
    retrieve_status = "completed" if memory_context is not None else "pending"
    steps: list[MacroPlanStep] = [
        _step("memory_retrieve", "memory", "retrieve", status=retrieve_status),
        _step("team1_research", "team1", "run_research"),
        _step("team2_results", "team2", "run_results"),
        _step(
            "memory_store",
            "memory",
            "store",
            reason="Runs only after G_confirm (Phase C5)",
        ),
    ]

    return {
        "plan_id": f"mp_{rid[:8]}",
        "thread_id": thread_id,
        "user_prompt": user_prompt,
        "steps": steps,
        "team2_enabled": True,
    }


def should_run_team2(report: ResearchReport | None) -> bool:
    """
    Whether Team 2 should run after Team 1.

    Matches architecture §E.2 and Team 2 ``should_skip_team2_setup``.
    """

    if report is None:
        return False
    return not should_skip_team2_setup(report)


def apply_team1_to_macro_plan(
    plan: MacroPlan,
    report: ResearchReport,
) -> MacroPlan:
    """
    Update plan step statuses after Team 1 finishes.

    Marks ``team2_results`` skipped when Team 2 is not enabled.
    """

    team2_on = should_run_team2(report)
    updated: list[MacroPlanStep] = []

    for step in plan["steps"]:
        sid = step["step_id"]
        if sid == "team1_research":
            updated.append({**step, "status": "completed"})
        elif sid == "team2_results":
            if team2_on:
                updated.append({**step, "status": "pending"})
            else:
                updated.append(
                    {
                        **step,
                        "status": "skipped",
                        "reason": _team2_skip_reason(report),
                    }
                )
        else:
            updated.append(dict(step))

    return {**plan, "steps": updated, "team2_enabled": team2_on}


def mark_step_status(
    plan: MacroPlan,
    step_id: str,
    status: str,
    *,
    reason: str | None = None,
) -> MacroPlan:
    """Return a copy of ``plan`` with one step status updated."""

    updated: list[MacroPlanStep] = []
    for step in plan["steps"]:
        if step["step_id"] == step_id:
            row: MacroPlanStep = {**step, "status": status}  # type: ignore[typeddict-item]
            if reason:
                row["reason"] = reason
            updated.append(row)
        else:
            updated.append(dict(step))
    return {**plan, "steps": updated}


def _team2_skip_reason(report: ResearchReport) -> str:
    status = report.get("status") or "unknown"
    count = len(report.get("papers") or [])
    if status == "no_results":
        return "Team 1 status is no_results"
    if count < 1:
        return "Team 1 returned no papers"
    return "Team 2 not applicable"
