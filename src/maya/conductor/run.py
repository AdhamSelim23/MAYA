"""
Conductor CLI — hub run through Team 1 and Team 2 with proxied human gates.

Run::

    maya-conductor "papers on edge transformers"
    maya-conductor --resume --state-file conductor_snapshot.json

Requires ``OPENAI_*`` for LLM steps and ``MAYA_MCP_COMMAND`` for live MCP (when wired).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from maya.conductor.cli_io import (
    load_conductor_snapshot,
    print_macro_plan,
    print_run_outcome,
    read_user_prompt,
    save_conductor_snapshot,
)
from maya.conductor.interrupt_proxy import (
    collect_resume_payload,
    print_interrupt_banner,
)
from maya.conductor.orchestrator import (
    OrchestratorDeps,
    capture_checkpoint_snapshots,
    register_run_for_state,
    resume_run,
    start_run,
)
from maya.conductor.schemas.types import ConductorState
from maya.teams.research.cli_io import load_json_file, save_json_file


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Maya Conductor — Team 1 research then Team 2 results",
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Research question (if omitted, you will be prompted)",
    )
    parser.add_argument(
        "--thread-id",
        help="User thread id for memory and checkpoints (default: new uuid)",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        help="Conductor snapshot JSON (save on interrupt/done, load with --resume)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue from --state-file (re-registers team graphs from snapshot)",
    )
    parser.add_argument(
        "--resume-json",
        type=Path,
        help="JSON resume payload for the current gate (non-interactive)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write research_report.json and/or results_report.json when done",
    )
    return parser.parse_args(argv)


def _maybe_save_reports(state: ConductorState, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    research = state.get("research_report")
    results = state.get("results_report")
    if research:
        path = output_dir / "research_report.json"
        save_json_file(path, research)
        print(f"Wrote {path.resolve()}")
    if results:
        path = output_dir / "results_report.json"
        save_json_file(path, results)
        print(f"Wrote {path.resolve()}")


def _save_snapshot_if_requested(
    state: ConductorState,
    path: Path | None,
) -> None:
    if path is None:
        return
    if state.get("phase") == "failed":
        return
    try:
        t1, t2 = capture_checkpoint_snapshots(state["thread_id"])
    except ValueError:
        t1, t2 = {}, None
    save_conductor_snapshot(path, state=state, team1_values=t1, team2_values=t2)


def _resolve_resume_payload(
    state: ConductorState,
    resume_json: Path | None,
) -> dict[str, Any]:
    pending = state.get("pending_interrupt")
    if not pending:
        raise ValueError("no pending interrupt to resume")

    if resume_json is not None:
        data = load_json_file(resume_json)
        if not isinstance(data, dict):
            raise ValueError("--resume-json must be a JSON object")
        return data

    print_interrupt_banner(pending)
    return collect_resume_payload(pending)


def drive_conductor_loop(
    state: ConductorState,
    *,
    state_file: Path | None = None,
    resume_json: Path | None = None,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    """
    Process gates until ``done`` or ``failed``.

    Saves ``state_file`` after each interrupt when set.
    """

    first_resume_json = resume_json

    while state.get("phase") not in ("done", "failed"):
        # Includes team1, team2, await_g_confirm while pending_interrupt is set
        pending = state.get("pending_interrupt")
        if not pending:
            break

        payload = _resolve_resume_payload(
            state,
            first_resume_json if first_resume_json else None,
        )
        first_resume_json = None

        state = resume_run(state, payload, deps=deps)
        print_macro_plan(state)
        _save_snapshot_if_requested(state, state_file)

    return state


def run_resume_from_snapshot(
    snapshot_path: Path,
    *,
    resume_json: Path | None = None,
    output: Path | None = None,
    report_output: Path | None = None,
    deps: OrchestratorDeps | None = None,
) -> int:
    """Load snapshot, register graphs, and continue the run."""

    conductor, team1_values, team2_values = load_conductor_snapshot(snapshot_path)
    register_run_for_state(
        conductor,
        team1_values=team1_values,
        team2_values=team2_values,
        deps=deps,
    )

    print_macro_plan(conductor)
    if conductor.get("pending_interrupt"):
        conductor = drive_conductor_loop(
            conductor,
            state_file=snapshot_path,
            resume_json=resume_json,
            deps=deps,
        )
    elif conductor.get("phase") not in ("done", "failed"):
        print(
            "Snapshot has no pending interrupt; nothing to resume.",
            file=sys.stderr,
        )
        return 2

    print_run_outcome(conductor)
    _save_snapshot_if_requested(conductor, snapshot_path)
    if report_output and conductor.get("phase") == "done":
        _maybe_save_reports(conductor, report_output)
    if output and conductor.get("research_report"):
        save_json_file(output, conductor["research_report"])
    return 0 if conductor.get("phase") == "done" else 1


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    report_out = args.output

    if args.resume:
        if not args.state_file:
            print("--resume requires --state-file", file=sys.stderr)
            sys.exit(2)
        code = run_resume_from_snapshot(
            args.state_file,
            resume_json=args.resume_json,
            report_output=report_out,
            deps=None,
        )
        sys.exit(code)

    try:
        prompt = read_user_prompt(args.prompt)
    except SystemExit as exc:
        sys.exit(exc.code if exc.code is not None else 0)

    state = start_run(prompt, thread_id=args.thread_id)
    print_macro_plan(state)

    if state.get("pending_interrupt") and args.state_file and not args.resume_json:
        print_interrupt_banner(state["pending_interrupt"])
        _save_snapshot_if_requested(state, args.state_file)
        print(
            f"\nStopped at gate. Resume with:\n"
            f"  maya-conductor --resume --state-file {args.state_file}"
        )
        sys.exit(0)

    state = drive_conductor_loop(
        state,
        state_file=args.state_file,
        resume_json=args.resume_json,
        deps=None,
    )

    print_run_outcome(state)
    _save_snapshot_if_requested(state, args.state_file)

    if report_out and state.get("phase") == "done":
        _maybe_save_reports(state, report_out)

    if state.get("phase") == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
