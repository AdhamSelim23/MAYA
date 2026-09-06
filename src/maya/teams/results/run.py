"""
Team 2 results CLI — full-text analysis and draft report.

Run::

    maya-results --from-report research_report.json

Requires ``OPENAI_*`` for LLM steps and ``MAYA_MCP_COMMAND`` (or results override) for full text.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.cli_io import (
    extract_interrupt_value,
    load_json_file,
    print_json,
    prompt_line,
    prompt_yes_no,
    save_json_file,
)
from maya.teams.results.graph.build import build_team2_graph
from maya.teams.results.graph.execute_build import build_execute_graph
from maya.teams.results.graph.setup_build import build_setup_graph
from maya.teams.results.schemas.types import G3ResumePayload
from maya.teams.results.validation import validate_research_report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Maya Team 2 — full-text results and ranked draft report",
    )
    parser.add_argument(
        "--from-report",
        type=Path,
        required=False,
        help="Team 1 ResearchReport JSON file (required unless --resume)",
    )
    parser.add_argument(
        "--thread-id",
        help="Checkpoint thread id (default: new uuid per run)",
    )
    parser.add_argument(
        "--through-g3",
        action="store_true",
        help="Run setup through G3 interrupt; save snapshot and exit",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Only run execute subgraph using --state-file (after G3)",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        help="JSON state snapshot (for --plan-only or --resume)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from --state-file (G3 or execute) using stored thread-id",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write final state or snapshot JSON here",
    )
    return parser.parse_args(argv)


def _graph_config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _load_research_report(path: Path) -> ResearchReport:
    data = load_json_file(path)
    if not isinstance(data, dict):
        raise ValueError("research report must be a JSON object")
    validate_research_report(data)  # type: ignore[arg-type]
    return data  # type: ignore[return-value]


def _collect_g3_resume(interrupt_value: dict[str, Any]) -> G3ResumePayload:
    """Interactive G3: select papers to deep-read."""

    offered = interrupt_value.get("papers_offered") or []
    user_prompt = interrupt_value.get("user_prompt") or ""

    print("\n--- Gate G3: select papers for full-text analysis ---\n")
    if user_prompt:
        print(f"Research question: {user_prompt}\n")

    if not offered:
        print("No papers offered.", file=sys.stderr)
        sys.exit(1)

    print("Papers (by Team 1 relevance score):")
    for paper in offered:
        cand = paper.get("candidate", {})
        print(
            f"  [{cand.get('candidate_id')}] "
            f"{cand.get('title', '?')[:70]} "
            f"(score={paper.get('relevance_score')})"
        )

    default_ids = ",".join(
        p["candidate"]["candidate_id"] for p in offered[: min(3, len(offered))]
    )
    selected_raw = prompt_line(
        "Candidate ids to analyze (comma-separated)",
        default=default_ids,
    )
    selected_ids = [part.strip() for part in selected_raw.split(",") if part.strip()]

    if not prompt_yes_no(f"Analyze {len(selected_ids)} paper(s)?", default_yes=True):
        print("Aborted.", file=sys.stderr)
        sys.exit(1)

    return {"confirmed": True, "selected_candidate_ids": selected_ids}


def _save_snapshot(
    graph,
    config: dict[str, Any],
    path: Path,
    *,
    thread_id: str,
) -> None:
    state = graph.get_state(config)
    snapshot = {
        "thread_id": thread_id,
        "values": state.values if state else {},
    }
    save_json_file(path, snapshot)
    print(f"\nSnapshot saved to {path.resolve()}")


def _load_snapshot(path: Path) -> tuple[str, dict[str, Any]]:
    data = load_json_file(path)
    if not isinstance(data, dict) or "values" not in data:
        raise ValueError("state file must contain 'thread_id' and 'values'")
    thread_id = str(data.get("thread_id") or uuid.uuid4().hex)
    values = data["values"]
    if not isinstance(values, dict):
        raise ValueError("snapshot 'values' must be an object")
    return thread_id, values


def _print_results_report(result: dict[str, Any]) -> None:
    report = result.get("team_report")
    if not report:
        print_json(result, title="Final state (no team_report)")
        return
    print_json(report.get("stats"), title="Results stats")
    print(f"\nStatus: {report.get('status')}")
    print(f"Notes: {report.get('notes_for_conductor')}")
    ranked = report.get("ranked_papers") or []
    if ranked:
        print(f"\nRanked papers ({len(ranked)}):")
        for row in ranked[:15]:
            print(
                f"  #{row.get('rank')} {row.get('title', '?')[:60]} "
                f"(results={row.get('results_rank_score')}, "
                f"team1={row.get('team1_relevance_score')})"
            )
            print(f"      {row.get('brief_descriptor', '')[:80]}")
    draft = report.get("draft_markdown") or ""
    if draft:
        print("\n--- Draft (preview) ---\n")
        print(draft[:2000])
        if len(draft) > 2000:
            print("\n... [truncated]")


def run_plan_only(state_file: Path, output: Path | None) -> None:
    """Run execute subgraph from a saved post-G3 state."""

    thread_id, values = _load_snapshot(state_file)
    checkpointer = MemorySaver()
    graph = build_execute_graph().compile(checkpointer=checkpointer)
    config = _graph_config(thread_id)
    graph.update_state(config, values)

    print("\n--- Plan only (execute subgraph) ---\n")
    result = graph.invoke(None, config)
    tasks = result.get("analysis_tasks") or values.get("analysis_tasks") or []
    print_json(tasks, title=f"Analysis tasks ({len(tasks)})")
    print(f"researcher_count: {result.get('researcher_count', len(tasks))}")

    if output:
        save_json_file(
            output,
            {"analysis_tasks": tasks, "researcher_count": len(tasks)},
        )


def run_full_team2(
    graph,
    config: dict[str, Any],
    research_report: ResearchReport,
) -> dict[str, Any]:
    """Run full Team 2 graph with G3 paper selection."""

    result = graph.invoke(
        {"research_report": research_report, "phase": "prepare"},
        config,
    )

    if result.get("phase") == "done" and result.get("team_report"):
        return result

    interrupt = extract_interrupt_value(result)
    if interrupt and interrupt.get("kind") == "g3":
        g3_payload = _collect_g3_resume(interrupt)
        result = graph.invoke(Command(resume=g3_payload), config)

    return result


def run_resume_g3_execute(
    graph,
    config: dict[str, Any],
    snapshot_path: Path,
) -> dict[str, Any]:
    """Resume from snapshot at G3 through execute."""

    thread_id, values = _load_snapshot(snapshot_path)
    if config["configurable"]["thread_id"] != thread_id:
        config = _graph_config(thread_id)

    graph.update_state(config, values)

    interrupt = extract_interrupt_value(values) or {
        "kind": "g3",
        "papers_offered": values.get("papers_offered"),
        "user_prompt": (values.get("research_report") or {}).get("user_prompt"),
    }
    g3_payload = _collect_g3_resume(interrupt)
    return graph.invoke(Command(resume=g3_payload), config)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    if args.plan_only:
        if not args.state_file:
            print("--plan-only requires --state-file", file=sys.stderr)
            sys.exit(2)
        run_plan_only(args.state_file, args.output)
        return

    thread_id = args.thread_id or uuid.uuid4().hex
    checkpointer = MemorySaver()
    config = _graph_config(thread_id)

    if args.resume and args.state_file:
        graph = build_team2_graph(checkpointer=checkpointer)
        result = run_resume_g3_execute(graph, config, args.state_file)
        _print_results_report(result)
        if args.output:
            _save_snapshot(graph, config, args.output, thread_id=thread_id)
        return

    if not args.from_report:
        print("--from-report is required for a new run", file=sys.stderr)
        sys.exit(2)

    research_report = _load_research_report(args.from_report)

    if args.through_g3:
        setup = build_setup_graph().compile(checkpointer=checkpointer)
        result = setup.invoke(
            {"research_report": research_report, "phase": "prepare"},
            config,
        )
        if args.output:
            _save_snapshot(setup, config, args.output, thread_id=thread_id)
        print(f"\nThread id for resume: {thread_id}")
        interrupt = extract_interrupt_value(result)
        if interrupt:
            print_json(interrupt, title="G3 interrupt payload")
        return

    graph = build_team2_graph(checkpointer=checkpointer)
    result = run_full_team2(graph, config, research_report)
    _print_results_report(result)
    if args.output:
        _save_snapshot(graph, config, args.output, thread_id=thread_id)


if __name__ == "__main__":
    main()
