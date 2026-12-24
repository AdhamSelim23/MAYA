"""
Conductor memory retrieve / store steps (calls ``maya.memory`` only).
"""

from __future__ import annotations

from collections.abc import Callable

from maya.conductor.macro_plan import mark_step_status
from maya.conductor.schemas.types import ConductorState
from maya.memory.retrieve import retrieve_memory
from maya.memory.schemas.types import MemoryContext, MemoryRecord, StoreMemoryResult
from maya.memory.store import store_memory
from maya.safe_errors import report


def run_memory_retrieve(
    state: ConductorState,
    *,
    retrieve_fn: Callable[[str], MemoryContext] = retrieve_memory,
) -> ConductorState:
    """
    Load prior memory for ``thread_id`` and mark macro step completed.

    Missing DB or empty thread is non-fatal (empty context).
    """

    ctx = retrieve_fn(state["thread_id"])
    plan = mark_step_status(state["macro_plan"], "memory_retrieve", "completed")
    return {**state, "memory_context": ctx, "macro_plan": plan}


def build_memory_record_from_state(
    state: ConductorState,
    *,
    storage_mode: str,
    include_research_report: bool,
    include_results_report: bool,
) -> MemoryRecord:
    """Assemble a ``MemoryRecord`` for ``store_memory``."""

    record: MemoryRecord = {
        "thread_id": state["thread_id"],
        "run_id": state["run_id"],
        "user_prompt": state["user_prompt"],
        "storage_mode": storage_mode,  # type: ignore[typeddict-item]
    }
    if include_research_report and state.get("research_report"):
        record["research_report"] = dict(state["research_report"])  # type: ignore[arg-type]
    if include_results_report and state.get("results_report"):
        record["results_report"] = dict(state["results_report"])  # type: ignore[arg-type]
    return record


def run_memory_store(
    state: ConductorState,
    *,
    storage_mode: str = "compact",
    include_research_report: bool = True,
    include_results_report: bool = True,
    store_fn: Callable[[MemoryRecord], StoreMemoryResult] = store_memory,
) -> tuple[ConductorState, bool, str | None]:
    """
    Persist memory after G_confirm.

    Returns:
        ``(updated_state, memory_stored, error_message)``
    """

    record = build_memory_record_from_state(
        state,
        storage_mode=storage_mode,
        include_research_report=include_research_report,
        include_results_report=include_results_report,
    )
    try:
        store_fn(record)
    except Exception as exc:
        message = report("memory store failed", exc)
        plan = mark_step_status(
            state["macro_plan"],
            "memory_store",
            "failed",
            reason=message,
        )
        return {**state, "macro_plan": plan, "error": message}, False, message

    plan = mark_step_status(state["macro_plan"], "memory_store", "completed")
    return {**state, "macro_plan": plan}, True, None
