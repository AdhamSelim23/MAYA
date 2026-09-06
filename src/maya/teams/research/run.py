"""
Team 1 research CLI — interactive literature search pipeline.

Run::

    python -m maya.teams.research.run

Requires ``OPENAI_API_KEY`` for LLM steps and ``MAYA_MCP_COMMAND`` for live search.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from maya.teams.research.cli_io import (
    extract_interrupt_value,
    load_json_file,
    print_json,
    prompt_line,
    prompt_yes_no,
    save_json_file,
)
from maya.teams.research.graph.build import build_team1_graph
from maya.teams.research.graph.execute_build import build_execute_graph
from maya.teams.research.graph.setup_build import build_setup_graph
from maya.teams.research.schemas.types import (
    ExtractionScheme,
    G1ResumePayload,
    G2ResumePayload,
    RelevanceForm,
)

# Example extraction scheme shown at G1 (user may replace via JSON file).
EXAMPLE_EXTRACTION_SCHEME: ExtractionScheme = {
    "version": "1",
    "fields": [
        {
            "key": "population",
            "label": "Population / setting",
            "type": "string",
            "required": True,
        },
        {
            "key": "method",
            "label": "Method / intervention",
            "type": "string",
            "required": True,
        },
        {
            "key": "outcome",
            "label": "Outcome measured",
            "type": "string",
            "required": False,
        },
        {
            "key": "study_type",
            "label": "Study type",
            "type": "enum",
            "required": False,
            "enum_values": ["RCT", "cohort", "review", "benchmark", "other"],
        },
    ],
}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Maya Team 1 — academic literature research pipeline",
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Research question (if omitted, you will be prompted)",
    )
    parser.add_argument(
        "--thread-id",
        help="Checkpoint thread id (default: new uuid per run)",
    )
    parser.add_argument(
        "--setup-only",
        action="store_true",
        help="Run setup until G2 interrupt (after G1); save snapshot and exit",
    )
    parser.add_argument(
        "--through-g2",
        action="store_true",
        help="Alias for --setup-only (stops before execute/MCP search)",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Only run execute subgraph using --state-file (after setup)",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        help="JSON state snapshot (for --plan-only or --resume)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from --state-file (G2 or execute) using stored thread-id",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write final state or snapshot JSON here",
    )
    return parser.parse_args(argv)


def _graph_config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _read_user_prompt(arg_prompt: str | None) -> str:
    if arg_prompt and arg_prompt.strip():
        return arg_prompt.strip()
    print("Maya Team 1 — literature search\n")
    while True:
        line = prompt_line("Your research question (empty to quit)")
        if not line:
            sys.exit(0)
        return line


def _collect_g1_resume(interrupt_value: dict[str, Any]) -> G1ResumePayload:
    """Interactive G1: pick variants, confirm tags, supply extraction scheme."""

    variants = interrupt_value.get("prompt_variants") or []
    tags = interrupt_value.get("tags") or []

    print("\n--- Gate G1: confirm setup ---\n")
    print("Prompt variants (pick one or more ids):")
    for variant in variants:
        print(f"  [{variant['id']}] {variant['label']}: {variant['interpretation_text']}")

    selected_raw = prompt_line(
        "Variant ids (comma-separated)",
        default=",".join(v["id"] for v in variants[:2]) if variants else "",
    )
    selected_ids = [part.strip() for part in selected_raw.split(",") if part.strip()]

    print_json(tags, title="Tags (from prompt handler — edit via file if needed)")
    tags_path = prompt_line("Path to tags JSON (Enter to keep tags above)", default="")
    if tags_path:
        tags = load_json_file(tags_path)

    print_json(EXAMPLE_EXTRACTION_SCHEME, title="Example extraction scheme")
    scheme_path = prompt_line(
        "Path to extraction scheme JSON (Enter for example schema)",
        default="",
    )
    if scheme_path:
        scheme: ExtractionScheme = load_json_file(scheme_path)
    else:
        if not prompt_yes_no("Use the example extraction scheme?", default_yes=True):
            print("Provide a scheme JSON file and re-run.", file=sys.stderr)
            sys.exit(1)
        scheme = EXAMPLE_EXTRACTION_SCHEME

    return {
        "confirmed": True,
        "selected_variant_ids": selected_ids,
        "tags": tags,
        "extraction_scheme": scheme,
    }


def _collect_g2_resume(interrupt_value: dict[str, Any]) -> G2ResumePayload:
    """Interactive G2: review/edit relevance form."""

    draft: RelevanceForm = interrupt_value.get("relevance_form_draft") or {
        "criteria": [],
        "total_score_formula": "weighted_sum",
    }

    print("\n--- Gate G2: relevance form ---\n")
    default_path = Path("relevance_form_draft.json")
    save_json_file(default_path, draft)
    print(f"Draft written to {default_path.resolve()}")
    print("Edit weights (must sum to 1.0) and criteria, then save the file.")

    form_path = prompt_line(
        "Path to edited relevance form JSON",
        default=str(default_path),
    )
    form: RelevanceForm = load_json_file(form_path)
    return {"relevance_form": form}


def _save_snapshot(
    graph,
    config: dict[str, Any],
    path: Path,
    *,
    thread_id: str,
) -> None:
    """Persist checkpoint values plus thread id for later resume."""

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


def _print_report(result: dict[str, Any]) -> None:
    report = result.get("team_report")
    if not report:
        print_json(result, title="Final state (no team_report)")
        return
    print_json(report.get("stats"), title="Report stats")
    print(f"\nStatus: {report.get('status')}")
    print(f"Notes: {report.get('notes_for_conductor')}")
    papers = report.get("papers") or []
    if papers:
        print(f"\nTop papers ({len(papers)}):")
        for paper in papers[:10]:
            cand = paper.get("candidate", {})
            print(
                f"  - {cand.get('title', '?')[:80]} "
                f"(score={paper.get('relevance_score')})"
            )


def run_plan_only(state_file: Path, output: Path | None) -> None:
    """Run execute subgraph from a saved post-setup state."""

    thread_id, values = _load_snapshot(state_file)
    checkpointer = MemorySaver()
    graph = build_execute_graph().compile(checkpointer=checkpointer)
    config = _graph_config(thread_id)

    # Seed checkpoint if this is a fresh in-memory saver (new CLI process).
    graph.update_state(config, values)

    print("\n--- Plan only (execute subgraph) ---\n")
    result = graph.invoke(None, config)
    tasks = result.get("search_tasks") or values.get("search_tasks") or []
    print_json(tasks, title=f"Search tasks ({len(tasks)})")
    print(f"searcher_count: {result.get('searcher_count', len(tasks))}")

    if output:
        save_json_file(output, {"search_tasks": tasks, "searcher_count": len(tasks)})


def run_setup_graph_until(
    graph,
    config: dict[str, Any],
    user_prompt: str,
    *,
    stop_after: str,
) -> dict[str, Any]:
    """
    Run setup with G1/G2 interrupts.

    ``stop_after`` is ``g1`` or ``g2`` (stop before resuming past that gate).
    """

    result = graph.invoke({"user_prompt": user_prompt, "phase": "setup"}, config)

    interrupt = extract_interrupt_value(result)
    if not interrupt or interrupt.get("kind") != "g1":
        return result

    g1_payload = _collect_g1_resume(interrupt)
    result = graph.invoke(Command(resume=g1_payload), config)
    if stop_after == "g1":
        return result

    interrupt = extract_interrupt_value(result)
    if not interrupt or interrupt.get("kind") != "g2":
        return result

    if stop_after == "g2":
        print_json(interrupt.get("relevance_form_draft"), title="G2 draft (review)")
        return result

    g2_payload = _collect_g2_resume(interrupt)
    return graph.invoke(Command(resume=g2_payload), config)


def run_full_team1(
    graph,
    config: dict[str, Any],
    user_prompt: str,
) -> dict[str, Any]:
    """Run full Team 1 graph with G1 and G2 prompts."""

    result = graph.invoke({"user_prompt": user_prompt, "phase": "setup"}, config)

    # G1
    interrupt = extract_interrupt_value(result)
    if interrupt and interrupt.get("kind") == "g1":
        g1_payload = _collect_g1_resume(interrupt)
        result = graph.invoke(Command(resume=g1_payload), config)

    # G2
    interrupt = extract_interrupt_value(result)
    if interrupt and interrupt.get("kind") == "g2":
        g2_payload = _collect_g2_resume(interrupt)
        result = graph.invoke(Command(resume=g2_payload), config)

    return result


def run_resume_g2_execute(
    graph,
    config: dict[str, Any],
    snapshot_path: Path,
) -> dict[str, Any]:
    """Resume: state file after G2 interrupt → finish execute."""

    thread_id, values = _load_snapshot(snapshot_path)
    if config["configurable"]["thread_id"] != thread_id:
        config = _graph_config(thread_id)

    graph.update_state(config, values)

    interrupt = extract_interrupt_value(values) or {
        "kind": "g2",
        "relevance_form_draft": values.get("relevance_form_draft"),
    }
    g2_payload = _collect_g2_resume(interrupt)
    return graph.invoke(Command(resume=g2_payload), config)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    through_g2 = args.setup_only or args.through_g2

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
        graph = build_team1_graph(checkpointer=checkpointer)
        result = run_resume_g2_execute(graph, config, args.state_file)
        _print_report(result)
        if args.output:
            _save_snapshot(graph, config, args.output, thread_id=thread_id)
        return

    user_prompt = _read_user_prompt(args.prompt)

    if through_g2:
        setup = build_setup_graph().compile(checkpointer=checkpointer)
        result = run_setup_graph_until(
            setup, config, user_prompt, stop_after="g2"
        )
        if args.output:
            _save_snapshot(setup, config, args.output, thread_id=thread_id)
        print(f"\nThread id for resume: {thread_id}")
        return

    graph = build_team1_graph(checkpointer=checkpointer)
    result = run_full_team1(graph, config, user_prompt)
    _print_report(result)
    if args.output:
        _save_snapshot(graph, config, args.output, thread_id=thread_id)


if __name__ == "__main__":
    main()
