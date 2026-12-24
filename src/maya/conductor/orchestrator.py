"""
Imperative Conductor orchestrator — Team 1, Team 2, memory, and G_confirm.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from maya import config
from maya.conductor.macro_plan import (
    apply_team1_to_macro_plan,
    build_macro_plan,
    mark_step_status,
    should_run_team2,
)
from maya.conductor.memory_steps import run_memory_retrieve, run_memory_store
from maya.conductor.progress import ProgressTracker, iter_stream_node_updates
from maya.conductor.research_settings import get_deep_search_refs_per_paper
from maya.conductor.schemas.types import ConductorInterrupt, ConductorState, RunProgress
from maya.conductor.summarize import build_memory_preview, build_run_summary
from maya.conductor.validation import (
    require_pending_interrupt,
    validate_g_confirm_resume,
    validate_resume_matches_interrupt,
    validate_user_prompt,
)
from maya.llm_usage import (
    TeamId,
    empty_token_usage_summary,
    merge_token_usage_summaries,
    token_usage_from_graph_result,
)
from maya.memory.retrieve import retrieve_memory
from maya.memory.schemas.types import MemoryContext, StoreMemoryResult
from maya.memory.store import store_memory
from maya.safe_errors import PublicError, report
from maya.teams.research.cli_io import extract_interrupt_value
from maya.teams.research.graph.build import build_team1_bundle, build_team1_graph
from maya.teams.research.progress_hooks import (
    set_grader_batch_callback,
    set_scorer_batch_callback,
)
from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.agents.results_manager import build_skipped_results_report
from maya.teams.results.graph.build import build_team2_bundle, build_team2_graph
from maya.teams.results.schemas.types import ResultsReport
from maya.teams.results.validation import should_skip_team2_setup

ProgressCallback = Callable[[RunProgress], None]


@dataclass
class _RunHandles:
    """Compiled team graphs and configs for one conductor thread."""

    checkpointer: MemorySaver
    team1_graph: Any
    team1_setup: Any
    team1_execute: Any
    team1_config: dict[str, Any]
    team2_graph: Any
    team2_setup: Any
    team2_execute: Any
    team2_config: dict[str, Any]


_RUNS: dict[str, _RunHandles] = {}


@dataclass
class OrchestratorDeps:
    """Injectable factories for tests."""

    build_team1: Callable[..., Any] = build_team1_graph
    build_team1_bundle: Callable[..., tuple[Any, Any, Any]] = build_team1_bundle
    build_team2: Callable[..., Any] = build_team2_graph
    build_team2_bundle: Callable[..., tuple[Any, Any, Any]] = build_team2_bundle
    checkpointer_factory: Callable[[], MemorySaver] = MemorySaver
    retrieve_memory: Callable[[str], MemoryContext] = retrieve_memory
    store_memory: Callable[..., StoreMemoryResult] = store_memory
    on_progress: ProgressCallback | None = None
    progress_tracker: ProgressTracker | None = None


DEFAULT_DEPS = OrchestratorDeps()


def team_checkpoint_id(thread_id: str, team: str) -> str:
    """LangGraph ``configurable.thread_id`` for a team subgraph."""

    return f"{thread_id}:{team}"


def _graph_config(checkpoint_id: str) -> dict[str, Any]:
    from maya.conductor.credential_context import CONFIG_KEY, active_cred_id_for_graph

    configurable: dict[str, Any] = {"thread_id": checkpoint_id}
    cred_id = active_cred_id_for_graph()
    if cred_id:
        configurable[CONFIG_KEY] = cred_id
    return {"configurable": configurable}


def _register_run(thread_id: str, handles: _RunHandles) -> None:
    _RUNS[thread_id] = handles


def _get_handles(thread_id: str) -> _RunHandles:
    handles = _RUNS.get(thread_id)
    if handles is None:
        raise PublicError("This run is no longer active — start a new run.")
    return handles


def _unregister_run(thread_id: str) -> None:
    _RUNS.pop(thread_id, None)


def release_run(thread_id: str) -> None:
    """Free the graphs and checkpoints of a run that will not be resumed."""

    _unregister_run(thread_id)


def _new_base_state(
    *,
    user_prompt: str,
    thread_id: str,
    run_id: str,
    deep_search_enabled: bool = False,
) -> ConductorState:
    return {
        "phase": "planning",
        "thread_id": thread_id,
        "run_id": run_id,
        "user_prompt": user_prompt,
        "deep_search_enabled": deep_search_enabled,
        "macro_plan": build_macro_plan(
            user_prompt=user_prompt,
            thread_id=thread_id,
            run_id=run_id,
        ),
        "research_report": None,
        "results_report": None,
        "pending_interrupt": None,
        "team1_checkpoint_id": team_checkpoint_id(thread_id, "team1"),
        "team2_checkpoint_id": team_checkpoint_id(thread_id, "team2"),
        "token_usage": empty_token_usage_summary(),
        "error": None,
    }


def _with_team_token_usage(
    state: ConductorState,
    team_result: dict[str, Any] | None,
    *,
    team: TeamId,
) -> ConductorState:
    """Merge token counts from a team graph invoke into conductor state."""

    team_summary = token_usage_from_graph_result(team_result, team=team)
    merged = merge_token_usage_summaries(
        state.get("token_usage"),
        team_summary,
    )
    return {**state, "token_usage": merged}


def _interrupt_from_result(
    result: dict[str, Any],
    *,
    team: str,
) -> ConductorInterrupt | None:
    payload = extract_interrupt_value(result)
    if not payload:
        return None
    kind = payload.get("kind")
    if kind in ("g1", "g2", "g3"):
        return {
            "kind": kind,
            "team": team,  # type: ignore[typeddict-item]
            "payload": payload,
        }
    return None


def _g_confirm_interrupt(preview: dict[str, Any]) -> ConductorInterrupt:
    return {
        "kind": "g_confirm",
        "team": "conductor",
        "payload": preview,
    }


def _research_report_from_result(result: dict[str, Any]) -> ResearchReport | None:
    report = result.get("team_report")
    if report is not None:
        return report  # type: ignore[return-value]
    return None


def _results_report_from_result(
    result: dict[str, Any],
    *,
    research_report: ResearchReport,
) -> ResultsReport:
    report = result.get("team_report")
    if report is not None:
        return report  # type: ignore[return-value]
    if should_skip_team2_setup(research_report):
        return build_skipped_results_report(research_report)
    raise RuntimeError("Team 2 finished without team_report")


def _finish_run_without_memory(state: ConductorState) -> ConductorState:
    """Complete the run when memory storage is disabled."""

    plan = mark_step_status(
        state["macro_plan"],
        "memory_store",
        "skipped",
        reason="Memory storage disabled",
    )
    _unregister_run(state["thread_id"])
    return _stamp_run_complete_timing(
        {
            **state,
            "phase": "done",
            "macro_plan": plan,
            "pending_interrupt": None,
            "run_summary": build_run_summary(
                {**state, "macro_plan": plan},
                memory_stored=False,
            ),
        }
    )


def _enter_g_confirm(state: ConductorState) -> ConductorState:
    """Pause at G_confirm before unregistering team graphs."""

    preview = build_memory_preview(state)
    interrupt = _g_confirm_interrupt(dict(preview))
    plan = mark_step_status(
        state["macro_plan"],
        "memory_store",
        "pending",
        reason="Awaiting G_confirm",
    )
    return {
        **state,
        "phase": "await_g_confirm",
        "macro_plan": plan,
        "memory_preview": preview,
        "pending_interrupt": interrupt,
        "run_summary": build_run_summary(state, memory_stored=False),
    }


def _stamp_team2_start(state: ConductorState) -> ConductorState:
    """Record when Team 2 / researchers begin (once per run)."""

    if state.get("team2_started_at") is not None:
        return state
    return {**state, "team2_started_at": time.time()}


def _stamp_results_team_done(state: ConductorState) -> ConductorState:
    """Freeze results-team elapsed when analysis and draft finish."""

    started = state.get("team2_started_at")
    if started is None:
        return state
    elapsed = max(0.0, time.time() - float(started))
    return {**state, "results_team_elapsed_sec": elapsed}


def _stamp_run_complete_timing(state: ConductorState) -> ConductorState:
    """Freeze wall-clock elapsed from Team 2 start through run complete."""

    started = state.get("team2_started_at")
    if started is None:
        return state
    elapsed = max(0.0, time.time() - float(started))
    return {**state, "run_elapsed_sec": elapsed}


def _after_teams_complete(state: ConductorState) -> ConductorState:
    """Teams finished — offer memory store via G_confirm, or finish when disabled."""

    stamped = _stamp_results_team_done(state)
    if not config.is_memory_enabled():
        return _finish_run_without_memory(stamped)
    return _enter_g_confirm(stamped)


def _handle_g_confirm_resume(
    state: ConductorState,
    payload: dict[str, Any],
    *,
    store_fn: Callable[..., StoreMemoryResult],
) -> ConductorState:
    """Apply G_confirm resume: optional memory store, then ``done``."""

    resume = validate_g_confirm_resume(payload)
    cleared: ConductorState = {**state, "pending_interrupt": None}

    if not resume.get("confirmed"):
        plan = mark_step_status(
            cleared["macro_plan"],
            "memory_store",
            "skipped",
            reason="User declined storage",
        )
        _unregister_run(state["thread_id"])
        return _stamp_run_complete_timing(
            {
                **cleared,
                "phase": "done",
                "macro_plan": plan,
                "run_summary": build_run_summary(
                    {**cleared, "macro_plan": plan},
                    memory_stored=False,
                ),
            }
        )

    save_thread_id = (resume.get("thread_id") or "").strip()
    if save_thread_id:
        cleared = {**cleared, "thread_id": save_thread_id}

    stored_state, stored, err = run_memory_store(
        cleared,
        storage_mode=resume.get("storage_mode") or "compact",
        include_research_report=bool(resume.get("include_research_report", True)),
        include_results_report=bool(resume.get("include_results_report", True)),
        store_fn=store_fn,
    )
    summary = build_run_summary(stored_state, memory_stored=stored)
    if err:
        summary = {
            **summary,
            "notes": f"{summary.get('notes', '')} Memory store failed: {err}".strip(),
        }
    _unregister_run(state["thread_id"])
    return _stamp_run_complete_timing(
        {
            **stored_state,
            "phase": "done",
            "pending_interrupt": None,
            "run_summary": summary,
        }
    )


def _fail_run(state: ConductorState, message: str) -> ConductorState:
    _unregister_run(state["thread_id"])
    return _stamp_run_complete_timing(
        {
            **state,
            "phase": "failed",
            "pending_interrupt": None,
            "error": message,
        }
    )


def _set_interrupt(state: ConductorState, interrupt: ConductorInterrupt) -> ConductorState:
    if interrupt["kind"] == "g_confirm":
        phase = "await_g_confirm"
    elif interrupt["team"] == "team1":
        phase = "team1"
    else:
        phase = "team2"
    return {**state, "phase": phase, "pending_interrupt": interrupt}


def _emit_progress(
    deps: OrchestratorDeps | None,
    tracker: ProgressTracker,
) -> None:
    if deps and deps.on_progress:
        deps.on_progress(tracker.to_progress())


def _graph_result_after_stream(graph: Any, config: dict[str, Any]) -> dict[str, Any]:
    """Build an invoke-shaped result dict from checkpoint state after streaming."""

    snap = graph.get_state(config)
    values = dict(snap.values) if snap and snap.values else {}
    if snap and getattr(snap, "interrupts", None):
        values = {**values, "__interrupt__": list(snap.interrupts)}
    return values


def _stream_graph(
    graph: Any,
    input_value: dict[str, Any] | Command,
    config: dict[str, Any],
    *,
    team: str,
    tracker: ProgressTracker,
    deps: OrchestratorDeps | None,
) -> dict[str, Any]:
    """Stream graph updates for live progress; fall back to invoke when needed."""

    stream_fn = getattr(graph, "stream", None)
    if not (deps and deps.on_progress and callable(stream_fn)):
        return graph.invoke(input_value, config)

    def _on_grader_batch(info: dict) -> None:
        tracker.apply_grader_batch(info)
        _emit_progress(deps, tracker)

    def _on_scorer_batch(info: dict) -> None:
        tracker.apply_scorer_batch(info)
        _emit_progress(deps, tracker)

    set_grader_batch_callback(_on_grader_batch)
    set_scorer_batch_callback(_on_scorer_batch)
    try:
        for chunk in stream_fn(
            input_value,
            config,
            stream_mode="updates",
            subgraphs=True,
        ):
            for node, update in iter_stream_node_updates(chunk):
                if node in ("setup", "execute"):
                    continue
                tracker.apply_node(team, node, update)
                _emit_progress(deps, tracker)
    finally:
        set_grader_batch_callback(None)
        set_scorer_batch_callback(None)

    return _graph_result_after_stream(graph, config)


def _progress_tracker(deps: OrchestratorDeps | None, *, team: str) -> ProgressTracker:
    if deps and deps.progress_tracker is not None:
        tracker = deps.progress_tracker
        tracker.team = team
        return tracker
    return ProgressTracker(team=team)


def _invoke_team1(
    state: ConductorState,
    handles: _RunHandles,
    input_value: dict[str, Any] | Command,
    *,
    deps: OrchestratorDeps | None = None,
) -> dict[str, Any]:
    tracker = _progress_tracker(deps, team="team1")
    if deps and deps.on_progress:
        tracker.agent_label = "Team 1"
        tracker.detail = "Running research pipeline…"
        _emit_progress(deps, tracker)
    return _stream_graph(
        handles.team1_graph,
        input_value,
        handles.team1_config,
        team="team1",
        tracker=tracker,
        deps=deps,
    )


def _invoke_team2(
    state: ConductorState,
    handles: _RunHandles,
    input_value: dict[str, Any] | Command,
    *,
    deps: OrchestratorDeps | None = None,
) -> dict[str, Any]:
    tracker = _progress_tracker(deps, team="team2")
    if deps and deps.on_progress:
        tracker.agent_label = "Team 2"
        tracker.detail = "Running results pipeline…"
        _emit_progress(deps, tracker)
    return _stream_graph(
        handles.team2_graph,
        input_value,
        handles.team2_config,
        team="team2",
        tracker=tracker,
        deps=deps,
    )


def _run_team1_until_blocked(
    state: ConductorState,
    handles: _RunHandles,
    *,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    plan = mark_step_status(state["macro_plan"], "team1_research", "running")
    state = {**state, "phase": "team1", "macro_plan": plan}

    result = _invoke_team1(
        state,
        handles,
        {
            "user_prompt": state["user_prompt"],
            "phase": "setup",
            "deep_search_enabled": bool(state.get("deep_search_enabled")),
            "deep_search_refs_per_paper": get_deep_search_refs_per_paper(),
        },
        deps=deps,
    )

    state = _with_team_token_usage(state, result, team="team1")

    interrupt = _interrupt_from_result(result, team="team1")
    if interrupt:
        return _set_interrupt(state, interrupt)

    report = _research_report_from_result(result)
    if report is None:
        return _fail_run(state, "Team 1 ended without ResearchReport or interrupt")

    return _after_team1_complete(state, handles, report, deps=deps)


def _after_team1_complete(
    state: ConductorState,
    handles: _RunHandles,
    report: ResearchReport,
    *,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    plan = apply_team1_to_macro_plan(state["macro_plan"], report)
    state = {
        **state,
        "research_report": report,
        "macro_plan": plan,
        "pending_interrupt": None,
    }

    if not should_run_team2(report):
        skipped = build_skipped_results_report(report)
        state = {**state, "results_report": skipped}
        plan = mark_step_status(plan, "team2_results", "skipped")
        state["macro_plan"] = plan
        return _after_teams_complete(state)

    return _run_team2_until_blocked(state, handles, report, deps=deps)


def _run_team2_until_blocked(
    state: ConductorState,
    handles: _RunHandles,
    report: ResearchReport,
    *,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    plan = mark_step_status(state["macro_plan"], "team2_results", "running")
    state = _stamp_team2_start({**state, "phase": "team2", "macro_plan": plan})

    result = _invoke_team2(
        state,
        handles,
        {"research_report": report, "phase": "prepare"},
        deps=deps,
    )

    state = _with_team_token_usage(state, result, team="team2")

    if result.get("phase") == "done" and result.get("team_report"):
        results = _results_report_from_result(result, research_report=report)
        return _after_teams_complete({**state, "results_report": results})

    interrupt = _interrupt_from_result(result, team="team2")
    if interrupt:
        return _set_interrupt(state, interrupt)

    if should_skip_team2_setup(report):
        skipped = build_skipped_results_report(report)
        return _after_teams_complete({**state, "results_report": skipped})

    return _fail_run(state, "Team 2 ended without ResultsReport or G3 interrupt")


def register_run_for_state(
    state: ConductorState,
    *,
    team1_values: dict[str, Any] | None = None,
    team2_values: dict[str, Any] | None = None,
    deps: OrchestratorDeps | None = None,
) -> None:
    """
    Register team graphs for an existing ``thread_id`` (CLI resume across processes).

    Optionally seeds LangGraph checkpoints from saved ``values`` dicts.
    """

    tid = state["thread_id"]
    d = deps or DEFAULT_DEPS
    handles = _make_handles(tid, state, d)
    if team1_values:
        handles.team1_graph.update_state(handles.team1_config, team1_values)
    if team2_values:
        handles.team2_graph.update_state(handles.team2_config, team2_values)
    _register_run(tid, handles)


def _make_handles(
    thread_id: str,
    state: ConductorState | None,
    deps: OrchestratorDeps,
) -> _RunHandles:
    cp = deps.checkpointer_factory()
    team1_full, team1_setup, team1_execute = deps.build_team1_bundle(checkpointer=cp)
    team1_config = _graph_config(
        (state or {}).get("team1_checkpoint_id") or team_checkpoint_id(thread_id, "team1")
    )
    team2_full, team2_setup, team2_execute = deps.build_team2_bundle(checkpointer=cp)
    team2_config = _graph_config(
        (state or {}).get("team2_checkpoint_id") or team_checkpoint_id(thread_id, "team2")
    )
    return _RunHandles(
        checkpointer=cp,
        team1_graph=team1_full,
        team1_setup=team1_setup,
        team1_execute=team1_execute,
        team1_config=team1_config,
        team2_graph=team2_full,
        team2_setup=team2_setup,
        team2_execute=team2_execute,
        team2_config=team2_config,
    )


def capture_checkpoint_snapshots(
    thread_id: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """
    Read current Team 1/2 checkpoint ``values`` for persistence.

    Returns:
        ``(team1_values, team2_values)`` — team2 values may be empty dict.
    """

    handles = _get_handles(thread_id)
    t1 = handles.team1_graph.get_state(handles.team1_config)
    t2 = handles.team2_graph.get_state(handles.team2_config)
    v1 = dict(t1.values) if t1 and t1.values else {}
    v2 = dict(t2.values) if t2 and t2.values else None
    if v2 is not None and not v2:
        v2 = None
    return v1, v2


def start_run(
    user_prompt: str,
    thread_id: str | None = None,
    *,
    deep_search_enabled: bool = False,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    """
    Start a Conductor run through Team 1 (and Team 2 when applicable).

    Stops with ``pending_interrupt`` when a team human gate fires.
    Completes with ``phase=done`` when both teams finish without further gates.
    """

    prompt = validate_user_prompt(user_prompt)
    tid = (thread_id or "").strip() or uuid.uuid4().hex
    run_id = uuid.uuid4().hex
    d = deps or DEFAULT_DEPS

    state = _new_base_state(
        user_prompt=prompt,
        thread_id=tid,
        run_id=run_id,
        deep_search_enabled=deep_search_enabled,
    )
    handles = _make_handles(tid, state, d)
    _register_run(tid, handles)

    try:
        tracker = ProgressTracker()
        if config.is_memory_enabled():
            tracker.set_conductor("memory_retrieve")
            _emit_progress(d, tracker)
            state = run_memory_retrieve(state, retrieve_fn=d.retrieve_memory)
        else:
            plan = mark_step_status(
                state["macro_plan"],
                "memory_retrieve",
                "skipped",
                reason="Memory storage disabled",
            )
            state = {
                **state,
                "macro_plan": plan,
                "memory_context": {
                    "thread_id": tid,
                    "record_count": 0,
                    "snippets": [],
                },
            }
        return _run_team1_until_blocked(state, handles, deps=d)
    except Exception as exc:
        return _fail_run(state, report("run failed", exc))


def resume_run(
    state: ConductorState,
    payload: dict[str, Any],
    *,
    deps: OrchestratorDeps | None = None,
) -> ConductorState:
    """
    Resume after a proxied G1, G2, G3, or G_confirm interrupt.

    ``deps`` is used when re-registering team graphs or for memory store.
    """

    validate_resume_matches_interrupt(state, payload)
    pending = require_pending_interrupt(state)
    tid = state["thread_id"]
    d = deps or DEFAULT_DEPS
    kind = pending["kind"]

    if kind == "g_confirm":
        try:
            return _handle_g_confirm_resume(state, payload, store_fn=d.store_memory)
        except Exception as exc:
            return _fail_run(state, report("run failed", exc))

    try:
        handles = _get_handles(tid)
    except PublicError as exc:
        if deps is None:
            return _fail_run(state, str(exc))
        register_run_for_state(state, deps=deps)
        handles = _get_handles(tid)

    try:
        if kind in ("g1", "g2"):
            result = _invoke_team1(state, handles, Command(resume=payload), deps=d)
            cleared = {**state, "pending_interrupt": None}
            cleared = _with_team_token_usage(cleared, result, team="team1")
            interrupt = _interrupt_from_result(result, team="team1")
            if interrupt:
                return _set_interrupt(cleared, interrupt)
            research = _research_report_from_result(result)
            if research is None:
                return _fail_run(state, "Team 1 resume did not produce ResearchReport")
            return _after_team1_complete(cleared, handles, research, deps=d)

        if kind == "g3":
            research = state.get("research_report")
            if research is None:
                return _fail_run(state, "missing research_report for G3 resume")
            state = _stamp_team2_start({**state, "phase": "team2"})
            result = _invoke_team2(state, handles, Command(resume=payload), deps=d)
            cleared = {**state, "pending_interrupt": None}
            cleared = _with_team_token_usage(cleared, result, team="team2")
            interrupt = _interrupt_from_result(result, team="team2")
            if interrupt:
                return _set_interrupt(cleared, interrupt)
            results = _results_report_from_result(result, research_report=research)
            cleared = {**cleared, "results_report": results}
            return _after_teams_complete(cleared)

        return _fail_run(state, f"unsupported interrupt kind: {kind}")
    except Exception as exc:
        return _fail_run(state, report("run failed", exc))
