"""
CLI I/O for Conductor (snapshots, state files, reporting).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from maya.conductor.schemas.types import ConductorState
from maya.teams.research.cli_io import load_json_file, print_json, prompt_line, save_json_file


def save_conductor_snapshot(
    path: Path,
    *,
    state: ConductorState,
    team1_values: dict[str, Any],
    team2_values: dict[str, Any] | None = None,
) -> None:
    """Persist conductor state and team checkpoint values for ``--resume``."""

    data: dict[str, Any] = {
        "version": 1,
        "conductor": dict(state),
        "team1": {
            "thread_id": state.get("team1_checkpoint_id"),
            "values": team1_values,
        },
    }
    if team2_values is not None:
        data["team2"] = {
            "thread_id": state.get("team2_checkpoint_id"),
            "values": team2_values,
        }
    save_json_file(path, data)
    print(f"\nConductor snapshot saved to {path.resolve()}")


def load_conductor_snapshot(
    path: Path,
) -> tuple[ConductorState, dict[str, Any], dict[str, Any] | None]:
    """
    Load a snapshot written by :func:`save_conductor_snapshot`.

    Returns:
        ``(conductor_state, team1_values, team2_values)``
    """

    data = load_json_file(path)
    if not isinstance(data, dict):
        raise ValueError("snapshot must be a JSON object")

    conductor = data.get("conductor")
    team1 = data.get("team1")
    if not isinstance(conductor, dict):
        raise ValueError("snapshot missing 'conductor' object")
    if not isinstance(team1, dict) or "values" not in team1:
        raise ValueError("snapshot missing 'team1.values'")

    team1_values = team1["values"]
    if not isinstance(team1_values, dict):
        raise ValueError("team1.values must be an object")

    team2_values: dict[str, Any] | None = None
    team2 = data.get("team2")
    if team2 is not None:
        if not isinstance(team2, dict) or "values" not in team2:
            raise ValueError("snapshot 'team2' must include 'values'")
        team2_values = team2["values"]
        if not isinstance(team2_values, dict):
            raise ValueError("team2.values must be an object")

    return conductor, team1_values, team2_values  # type: ignore[return-value]


def print_macro_plan(state: ConductorState) -> None:
    """Show macro plan steps and statuses."""

    plan = state.get("macro_plan")
    if not plan:
        return
    print(f"\nMacro plan {plan.get('plan_id')} (team2_enabled={plan.get('team2_enabled')})")
    for step in plan.get("steps") or []:
        reason = step.get("reason")
        extra = f" — {reason}" if reason else ""
        print(f"  [{step.get('status')}] {step.get('step_id')} ({step.get('team')}){extra}")


def print_run_outcome(state: ConductorState) -> None:
    """Print terminal summary or failure."""

    phase = state.get("phase")
    if phase == "failed":
        print(f"\nRun failed: {state.get('error')}", flush=True)
        return

    if phase == "done":
        summary = state.get("run_summary")
        if summary:
            print_json(summary, title="Run summary")
        research = state.get("research_report")
        results = state.get("results_report")
        if research:
            print(
                f"\nResearch: status={research.get('status')}, "
                f"papers={len(research.get('papers') or [])}"
            )
        if results:
            print(
                f"Results: status={results.get('status')}, "
                f"ranked={len(results.get('ranked_papers') or [])}"
            )
            draft = str(results.get("draft_markdown") or "")
            if draft:
                print("\n--- Draft preview ---\n")
                print(draft[:1500])
                if len(draft) > 1500:
                    print("\n... [truncated]")
        return

    pending = state.get("pending_interrupt")
    if pending:
        kind = pending.get("kind")
        team = pending.get("team")
        print(f"\nPaused at {team} gate ({kind}).")
        if kind == "g_confirm" and state.get("memory_preview"):
            print_json(state["memory_preview"], title="Memory preview")
        print(f"Thread id: {state.get('thread_id')}")
        print("Resume with: maya-conductor --resume --state-file <snapshot.json>")
    else:
        print(f"\nPhase: {phase}")


def read_user_prompt(arg_prompt: str | None) -> str:
    """Read research question from argv or stdin."""

    if arg_prompt and arg_prompt.strip():
        return arg_prompt.strip()
    print("Maya Conductor — research → results pipeline\n")
    while True:
        line = prompt_line("Your research question (empty to quit)")
        if not line:
            raise SystemExit(0)
        return line
