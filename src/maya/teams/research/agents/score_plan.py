"""Plan parallel Scorer shards (``MAYA_SCORER_WORKERS``)."""

from __future__ import annotations

from maya.config import get_scorer_worker_count
from maya.teams.research.schemas.types import Team1State
from maya.teams.research.shard_planning import plan_score_tasks, total_scorer_batches


def run_score_plan(state: Team1State) -> dict[str, object]:
    graded_kept = list(state.get("graded_kept") or [])
    workers = get_scorer_worker_count()
    score_tasks = plan_score_tasks(graded_kept, workers)

    return {
        "score_tasks": score_tasks,
        "scorer_count": len(score_tasks),
        "scorer_batches_total": total_scorer_batches(score_tasks),
        "scorer_batches_done": 0,
        "scorers_completed": 0,
    }
