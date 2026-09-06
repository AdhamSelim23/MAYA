"""
Optional live progress callbacks for long-running Grader / Scorer LLM loops.

Set from the Conductor orchestrator during ``graph.stream`` so batch updates
reach the GUI without waiting for a whole LangGraph node to finish.

Uses a process-global callback in addition to ContextVar because LangGraph
parallel ``Send`` workers may run on threads that do not inherit context vars.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

GraderBatchCallback = Callable[[dict[str, Any]], None]
ScorerBatchCallback = Callable[[dict[str, Any]], None]

_grader_batch_cb: ContextVar[GraderBatchCallback | None] = ContextVar(
    "maya_grader_batch_cb",
    default=None,
)
_scorer_batch_cb: ContextVar[ScorerBatchCallback | None] = ContextVar(
    "maya_scorer_batch_cb",
    default=None,
)

_grader_batch_cb_global: GraderBatchCallback | None = None
_scorer_batch_cb_global: ScorerBatchCallback | None = None
_cb_lock = threading.Lock()


def set_grader_batch_callback(cb: GraderBatchCallback | None) -> None:
    global _grader_batch_cb_global
    with _cb_lock:
        _grader_batch_cb_global = cb
    _grader_batch_cb.set(cb)


def set_scorer_batch_callback(cb: ScorerBatchCallback | None) -> None:
    global _scorer_batch_cb_global
    with _cb_lock:
        _scorer_batch_cb_global = cb
    _scorer_batch_cb.set(cb)


def _resolve_callback(
    context_cb: GraderBatchCallback | None,
    global_cb: GraderBatchCallback | None,
) -> GraderBatchCallback | None:
    if context_cb is not None:
        return context_cb
    with _cb_lock:
        return global_cb


def emit_grader_batch(info: dict[str, Any]) -> None:
    cb = _resolve_callback(_grader_batch_cb.get(), _grader_batch_cb_global)
    if cb is not None:
        cb(info)


def emit_scorer_batch(info: dict[str, Any]) -> None:
    cb = _resolve_callback(_scorer_batch_cb.get(), _scorer_batch_cb_global)
    if cb is not None:
        cb(info)
