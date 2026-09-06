"""Format and compute search / Team 2 elapsed times for API and PDF export."""

from __future__ import annotations

import time
from typing import Any


def format_elapsed_minutes_seconds(seconds: float | None) -> str:
    """Format seconds as ``Xm Ys`` (minutes and seconds only)."""

    if seconds is None:
        return "—"
    total = max(0, int(round(float(seconds))))
    minutes, secs = divmod(total, 60)
    return f"{minutes}m {secs}s"


def elapsed_seconds_since(started_at: float | None) -> float | None:
    """Seconds from ``started_at`` (unix) to now."""

    if started_at is None:
        return None
    try:
        start = float(started_at)
    except (TypeError, ValueError):
        return None
    return max(0.0, time.time() - start)


def _freeze_search_elapsed(state: dict[str, Any]) -> dict[str, Any]:
    started = state.get("search_started_at")
    if started is None or state.get("search_elapsed_sec") is not None:
        return state
    elapsed = max(0.0, time.time() - float(started))
    return {**state, "search_elapsed_sec": elapsed}


def update_search_timing(state: dict[str, Any], progress: dict[str, Any]) -> dict[str, Any]:
    """
    Update search timer fields from live Team 1 progress.

    Search starts when the first search plan or searcher runs; it ends after the last
    ``merge_candidates`` (including a deep-search round when enabled).
    """

    st = dict(state)
    agent = str(progress.get("agent_id") or "")

    if agent == "research_manager_plan":
        planned = int(progress.get("search_tasks_planned") or 0)
        if planned > 0 and st.get("search_started_at") is None:
            st["search_started_at"] = time.time()
    elif agent == "searcher":
        if st.get("search_started_at") is None:
            st["search_started_at"] = time.time()
    elif agent == "merge_candidates":
        if st.get("search_started_at") is not None and st.get("search_elapsed_sec") is None:
            passes = int(st.get("_search_merge_pass") or 0) + 1
            st["_search_merge_pass"] = passes
            deep = bool(st.get("deep_search_enabled"))
            if not deep or passes >= 2:
                st = _freeze_search_elapsed(st)
    elif agent == "research_manager_report":
        if st.get("search_started_at") is not None and st.get("search_elapsed_sec") is None:
            st = _freeze_search_elapsed(st)

    return st


def resolve_search_elapsed_sec(state: dict[str, Any]) -> float | None:
    """Elapsed seconds for the search timer (frozen after search finishes)."""

    frozen = state.get("search_elapsed_sec")
    if frozen is not None:
        try:
            return max(0.0, float(frozen))
        except (TypeError, ValueError):
            pass

    if state.get("phase") == "team1":
        return elapsed_seconds_since(state.get("search_started_at"))

    return elapsed_seconds_since(state.get("search_started_at"))


def resolve_team2_elapsed_sec(state: dict[str, Any]) -> float | None:
    """
    Elapsed seconds for the Team 2 / results stopwatch in the GUI.

    Live during ``team2``; frozen at ``results_team_elapsed_sec`` once analysis finishes
    (including on G_confirm). ``run_elapsed_sec`` applies only after the run completes.
    """

    phase = state.get("phase")
    if phase in ("done", "failed"):
        run_elapsed = state.get("run_elapsed_sec")
        if run_elapsed is not None:
            try:
                return max(0.0, float(run_elapsed))
            except (TypeError, ValueError):
                pass

    results_elapsed = state.get("results_team_elapsed_sec")
    if results_elapsed is not None:
        try:
            return max(0.0, float(results_elapsed))
        except (TypeError, ValueError):
            pass

    if phase == "team2":
        return elapsed_seconds_since(state.get("team2_started_at"))

    return elapsed_seconds_since(state.get("team2_started_at"))
