"""
Results Manager: build ``analysis_tasks`` from G3-selected papers (no LLM).

Rules follow ``docs/team2-results-phase1-architecture.md`` section E.2.
"""

from __future__ import annotations

import math

from maya.config import (
    alpha_sequential_fulltext,
    get_max_analysis_tasks,
    get_max_papers_per_task,
)
from maya.teams.results.schemas.types import AnalysisTask, ScoredPaper


def _chunk_papers(papers: list[ScoredPaper], chunk_size: int) -> list[list[ScoredPaper]]:
    """Split papers into consecutive groups of at most ``chunk_size``."""

    if chunk_size < 1:
        chunk_size = 1
    groups: list[list[ScoredPaper]] = []
    for start in range(0, len(papers), chunk_size):
        groups.append(papers[start : start + chunk_size])
    return groups


def _papers_per_task_for_cap(paper_count: int, max_per_task: int, task_cap: int) -> int:
    """
    Increase batch size until ``ceil(n / per_task) <= task_cap``.

    Never drops papers — only merges into larger batches.
    """

    per_task = max(1, max_per_task)
    if paper_count < 1:
        return per_task
    while math.ceil(paper_count / per_task) > task_cap:
        per_task += 1
    return per_task


def plan_analysis_tasks(
    selected_papers: list[ScoredPaper],
    *,
    max_papers_per_task: int | None = None,
    max_analysis_tasks: int | None = None,
) -> list[AnalysisTask]:
    """
    Plan parallel Researcher tasks from G3-selected papers.

    Default policy: one paper per Researcher, up to ``max_analysis_tasks`` (10).
    When more papers are selected, batch size increases (e.g. 20 papers → 10
  researchers × 2 papers) so every paper is still analyzed without dropping any.

    Preserves ``selected_papers`` order (G3 resume order).

    Args:
        selected_papers: Papers the user chose at G3 (≥1).
        max_papers_per_task: Override env default batch size.
        max_analysis_tasks: Override env cap on parallel tasks.

    Returns:
        List of ``AnalysisTask`` for LangGraph ``Send`` fan-out.

    Raises:
        ValueError: if ``selected_papers`` is empty.
    """

    if not selected_papers:
        raise ValueError("plan_analysis_tasks requires at least one selected paper")

    if alpha_sequential_fulltext():
        groups = _chunk_papers(selected_papers, 1)
    else:
        per_task_limit = (
            max_papers_per_task
            if max_papers_per_task is not None
            else get_max_papers_per_task()
        )
        task_cap = (
            max_analysis_tasks
            if max_analysis_tasks is not None
            else get_max_analysis_tasks()
        )

        per_task = _papers_per_task_for_cap(
            len(selected_papers), per_task_limit, task_cap
        )
        groups = _chunk_papers(selected_papers, per_task)

    tasks: list[AnalysisTask] = []
    for group_index, group in enumerate(groups):
        candidate_ids = [p["candidate"]["candidate_id"] for p in group]
        task: AnalysisTask = {
            "task_id": f"at_g{group_index}",
            "candidate_ids": candidate_ids,
            "paper_count": len(group),
            "focus_note": f"Batch {group_index}: {len(group)} paper(s)",
        }
        tasks.append(task)

    return tasks


def plan_analysis_tasks_with_count(
    selected_papers: list[ScoredPaper],
    *,
    max_papers_per_task: int | None = None,
    max_analysis_tasks: int | None = None,
) -> tuple[list[AnalysisTask], int]:
    """
    Same as ``plan_analysis_tasks`` but also return ``researcher_count``.
    """

    tasks = plan_analysis_tasks(
        selected_papers,
        max_papers_per_task=max_papers_per_task,
        max_analysis_tasks=max_analysis_tasks,
    )
    return tasks, len(tasks)
