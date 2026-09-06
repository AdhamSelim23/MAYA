"""
Split candidate / graded lists across parallel Grader and Scorer workers.

Worker counts come from ``MAYA_GRADER_WORKERS`` / ``MAYA_SCORER_WORKERS`` (not Searcher count).
"""

from __future__ import annotations

import math

from maya.config import get_grader_batch_size, get_scorer_batch_size
from maya.teams.research.schemas.types import (
    GradeTask,
    GradedPaper,
    PaperCandidate,
    ScoreTask,
)


def split_evenly(items: list, worker_count: int) -> list[list]:
    """Partition *items* into at most *worker_count* non-empty chunks."""

    if not items:
        return []
    n = max(1, min(worker_count, len(items)))
    base, extra = divmod(len(items), n)
    chunks: list[list] = []
    idx = 0
    for i in range(n):
        size = base + (1 if i < extra else 0)
        if size <= 0:
            continue
        chunks.append(items[idx : idx + size])
        idx += size
    return chunks


def plan_grade_tasks(
    candidates: list[PaperCandidate],
    worker_count: int,
) -> list[GradeTask]:
    """Build one ``GradeTask`` per parallel Grader (≤ ``worker_count``)."""

    chunks = split_evenly(candidates, worker_count)
    tasks: list[GradeTask] = []
    for i, chunk in enumerate(chunks):
        tasks.append(
            {
                "task_id": f"gt_{i}",
                "worker_index": i,
                "candidates": chunk,
                "paper_count": len(chunk),
            }
        )
    return tasks


def plan_score_tasks(
    graded_kept: list[GradedPaper],
    worker_count: int,
) -> list[ScoreTask]:
    """Build one ``ScoreTask`` per parallel Scorer (≤ ``worker_count``)."""

    chunks = split_evenly(graded_kept, worker_count)
    tasks: list[ScoreTask] = []
    for i, chunk in enumerate(chunks):
        tasks.append(
            {
                "task_id": f"st_{i}",
                "worker_index": i,
                "graded_kept": chunk,
                "paper_count": len(chunk),
            }
        )
    return tasks


def total_grader_batches(tasks: list[GradeTask]) -> int:
    batch_size = get_grader_batch_size()
    return sum(
        math.ceil(len(t.get("candidates") or []) / batch_size) for t in tasks
    )


def total_scorer_batches(tasks: list[ScoreTask]) -> int:
    batch_size = get_scorer_batch_size()
    return sum(
        math.ceil(len(t.get("graded_kept") or []) / batch_size) for t in tasks
    )
