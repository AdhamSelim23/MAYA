"""Plan parallel Grader shards (``MAYA_GRADER_WORKERS``)."""

from __future__ import annotations

from maya.config import get_grader_worker_count
from maya.teams.research.schemas.types import Team1State
from maya.teams.research.shard_planning import plan_grade_tasks, total_grader_batches


def run_grade_plan(state: Team1State) -> dict[str, object]:
    candidates = list(state.get("candidates") or [])
    workers = get_grader_worker_count()
    grade_tasks = plan_grade_tasks(candidates, workers)

    return {
        "grade_tasks": grade_tasks,
        "grader_count": len(grade_tasks),
        "grader_batches_total": total_grader_batches(grade_tasks),
        "grader_batches_done": 0,
        "graders_completed": 0,
    }
