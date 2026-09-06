"""
Live run progress for the Conductor API and GUI.

Maps LangGraph node updates to human-readable agent status and paper counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from maya.conductor.schemas.types import RunProgress, SearchMissionProgress

_TEAM1_LABELS: dict[str, tuple[str, str]] = {
    "prompt_handler": ("prompt_handler", "Prompt handler"),
    "gate_g1": ("gate_g1", "Gate G1"),
    "apply_scheme": ("apply_scheme", "Apply extraction scheme"),
    "finalize_relevance": ("finalize_relevance", "Finalize relevance form"),
    "gate_g2": ("gate_g2", "Gate G2"),
    "research_manager_plan": ("research_manager_plan", "Research Manager"),
    "searcher": ("searcher", "Searcher"),
    "merge_candidates": ("merge_candidates", "Merge candidates"),
    "grade_plan": ("grade_plan", "Grade plan"),
    "grader": ("grader", "Grader"),
    "merge_graded": ("merge_graded", "Merge graded"),
    "score_plan": ("score_plan", "Score plan"),
    "scorer": ("scorer", "Scorer"),
    "merge_scored": ("merge_scored", "Merge scored"),
    "ds_collector_plan": ("ds_collector_plan", "DS Collector"),
    "research_manager_report": ("research_manager_report", "Research Manager"),
}

_TEAM2_LABELS: dict[str, tuple[str, str]] = {
    "prepare": ("prepare", "Results setup"),
    "gate_g3": ("gate_g3", "Gate G3"),
    "results_manager_plan": ("results_manager_plan", "Results Manager"),
    "researcher": ("researcher", "Researcher"),
    "merge_analyses": ("merge_analyses", "Merge analyses"),
    "draft_generator": ("draft_generator", "Draft generator"),
}

_CONDUCTOR_LABELS: dict[str, tuple[str, str]] = {
    "memory_retrieve": ("memory_retrieve", "Memory retrieve"),
    "memory_store": ("memory_store", "Memory store"),
    "starting": ("starting", "Conductor"),
}


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _detail_for_node(team: str, node: str, update: dict[str, Any]) -> str:
    if team == "team1" and node == "research_manager_plan":
        n = len(update.get("search_tasks") or [])
        c = int(update.get("searcher_count") or n)
        return f"Planning {c} searcher task{'s' if c != 1 else ''}"
    if team == "team1" and node == "searcher":
        diags = update.get("search_diagnostics") or []
        diag = diags[0] if diags and isinstance(diags[0], dict) else {}
        tid = diag.get("task_id") or ""
        found = len(update.get("raw_candidates") or [])
        goal = (diag.get("goal") or "").strip()
        if goal:
            short = goal if len(goal) <= 100 else goal[:97] + "…"
            return f"Searcher {tid}: {short} — {found} paper(s)"
        if tid:
            return f"Searching ({tid}) — {found} paper(s) this task"
        return f"Searching — {found} paper(s) this task"
    if team == "team1" and node == "merge_candidates":
        n = len(update.get("candidates") or [])
        raw = update.get("candidates_retrieved_count")
        if raw is not None:
            return f"Deduplicating {raw} retrieved → {n} unique"
        return f"Deduplicating → {n} unique"
    if team == "team1" and node == "grade_plan":
        count = int(update.get("grader_count") or 0)
        batches = int(update.get("grader_batches_total") or 0)
        return f"Planning {count} parallel grader{'s' if count != 1 else ''} ({batches} LLM batches)"
    if team == "team1" and node == "grader":
        kept = int(update.get("grader_shard_kept") or 0)
        rejected = int(update.get("grader_shard_rejected") or 0)
        return f"Shard finished — {kept} kept, {rejected} rejected"
    if team == "team1" and node == "merge_graded":
        kept = len(update.get("graded_kept") or [])
        rejected = len(update.get("rejected") or [])
        return f"Merged grading — {kept} kept, {rejected} rejected"
    if team == "team1" and node == "score_plan":
        count = int(update.get("scorer_count") or 0)
        batches = int(update.get("scorer_batches_total") or 0)
        return f"Planning {count} parallel scorer{'s' if count != 1 else ''} ({batches} LLM batches)"
    if team == "team1" and node == "scorer":
        scored = int(update.get("scorer_shard_scored") or 0)
        return f"Shard finished — {scored} scored"
    if team == "team1" and node == "merge_scored":
        scored = len(update.get("scored") or [])
        return f"Merged scoring — {scored} papers scored"
    if team == "team1" and node == "ds_collector_plan":
        n = len(update.get("search_tasks") or [])
        if n:
            return f"Collected {n} reference search task{'s' if n != 1 else ''}"
        return "No new references to search"
    if team == "team2" and node == "results_manager_plan":
        n = len(update.get("analysis_tasks") or [])
        return f"Planning {n} analysis task{'s' if n != 1 else ''}"
    if team == "team2" and node == "researcher":
        task = update.get("analysis_task") or {}
        pid = task.get("paper_id") or task.get("candidate_id") or ""
        if pid:
            return f"Analyzing paper {pid}"
        return "Analyzing paper"
    if team == "conductor" and node == "memory_retrieve":
        return "Loading prior memory for this thread"
    if team == "conductor" and node == "memory_store":
        return "Saving run to memory"
    labels = _TEAM1_LABELS if team == "team1" else _TEAM2_LABELS if team == "team2" else _CONDUCTOR_LABELS
    if node in labels:
        return f"{labels[node][1]} — running"
    return f"{node} — running"


@dataclass
class ProgressTracker:
    """Mutable accumulator merged into API ``progress`` JSON."""

    team: str = "conductor"
    agent_id: str = "starting"
    agent_label: str = "Conductor"
    detail: str = "Starting run…"
    search_tasks_planned: int = 0
    searcher_count: int = 0
    search_tasks_completed: int = 0
    papers_retrieved: int = 0
    papers_after_dedupe: int = 0
    papers_graded_kept: int = 0
    papers_scored: int = 0
    grader_count: int = 0
    graders_completed: int = 0
    grader_batches_total: int = 0
    grader_batches_done: int = 0
    scorer_count: int = 0
    scorers_completed: int = 0
    scorer_batches_total: int = 0
    scorer_batches_done: int = 0
    analysis_tasks_planned: int = 0
    papers_selected_total: int = 0
    researchers_completed: int = 0
    papers_analyzed: int = 0
    search_diagnostics: list[dict[str, Any]] = field(default_factory=list)
    _search_missions: list[SearchMissionProgress] = field(default_factory=list, repr=False)
    _papers_retrieved_accum: int = field(default=0, repr=False)
    _grader_kept_accum: int = field(default=0, repr=False)
    _scorer_done_accum: int = field(default=0, repr=False)
    _analyses_by_id: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _failed_tasks: list[dict[str, Any]] = field(default_factory=list, repr=False)

    def _mission_from_task(self, task: dict[str, Any]) -> SearchMissionProgress:
        return {
            "task_id": str(task.get("task_id") or ""),
            "goal": str(task.get("goal") or ""),
            "query": str(task.get("query") or ""),
            "variant_label": str(task.get("variant_label") or ""),
            "tag_labels": list(task.get("tag_labels") or []),
            "anchor_tag_labels": list(task.get("anchor_tag_labels") or []),
            "angle_tag_labels": list(task.get("angle_tag_labels") or []),
            "status": "pending",
            "papers_found": 0,
        }

    def _mark_mission_completed(self, task_id: str | None, papers_found: int) -> None:
        if not task_id:
            return
        for mission in self._search_missions:
            if mission.get("task_id") == task_id:
                mission["status"] = "completed"
                mission["papers_found"] = papers_found
                break

    def _refresh_mission_running(self) -> None:
        if not self._search_missions or self.searcher_count < 1:
            return
        if self.search_tasks_completed >= self.searcher_count:
            return
        in_search = self.agent_id == "searcher" or self.search_tasks_completed > 0
        if not in_search:
            return
        for mission in self._search_missions:
            if mission.get("status") != "completed":
                mission["status"] = "running"

    def apply_grader_batch(self, info: dict[str, Any]) -> None:
        """Live update while a Grader worker processes LLM batches."""

        self.team = "team1"
        self.agent_id = "grader"
        self.agent_label = "Grader"
        self.grader_batches_done += 1
        worker = int(info.get("worker_index") or 0) + 1
        count = int(info.get("grader_count") or self.grader_count or 1)
        batch_i = int(info.get("batch_index") or 0)
        batch_n = int(info.get("batch_total") or 0)
        kept = int(info.get("kept_so_far") or 0)
        total_batches = self.grader_batches_total or batch_n
        self.detail = (
            f"Grader {worker}/{count} — batch {batch_i}/{batch_n} "
            f"({self.grader_batches_done}/{total_batches} overall) — {kept} kept"
        )

    def apply_scorer_batch(self, info: dict[str, Any]) -> None:
        """Live update while a Scorer worker processes LLM batches."""

        self.team = "team1"
        self.agent_id = "scorer"
        self.agent_label = "Scorer"
        self.scorer_batches_done += 1
        worker = int(info.get("worker_index") or 0) + 1
        count = int(info.get("scorer_count") or self.scorer_count or 1)
        batch_i = int(info.get("batch_index") or 0)
        batch_n = int(info.get("batch_total") or 0)
        scored = int(info.get("scored_so_far") or 0)
        total_batches = self.scorer_batches_total or batch_n
        self.detail = (
            f"Scorer {worker}/{count} — batch {batch_i}/{batch_n} "
            f"({self.scorer_batches_done}/{total_batches} overall) — {scored} scored"
        )

    def set_conductor(self, step_id: str, *, detail: str | None = None) -> None:
        agent_id, label = _CONDUCTOR_LABELS.get(step_id, (step_id, step_id))
        self.team = "conductor"
        self.agent_id = agent_id
        self.agent_label = label
        self.detail = detail or _detail_for_node("conductor", step_id, {})

    def apply_node(self, team: str, node: str, update: dict[str, Any]) -> None:
        labels = (
            _TEAM1_LABELS
            if team == "team1"
            else _TEAM2_LABELS
            if team == "team2"
            else _CONDUCTOR_LABELS
        )
        agent_id, agent_label = labels.get(node, (node, node.replace("_", " ").title()))
        self.team = team
        self.agent_id = agent_id
        self.agent_label = agent_label
        self.detail = _detail_for_node(team, node, update)

        if team == "team1":
            if node == "research_manager_plan":
                tasks = update.get("search_tasks") or []
                self.search_tasks_planned = len(tasks)
                self.searcher_count = int(
                    update.get("searcher_count") or len(tasks)
                )
                self._search_missions = [
                    self._mission_from_task(t) for t in tasks if isinstance(t, dict)
                ]
            elif node == "searcher":
                batch = len(update.get("raw_candidates") or [])
                for row in update.get("search_diagnostics") or []:
                    if not isinstance(row, dict):
                        continue
                    self.search_diagnostics.append(row)
                    tid = row.get("task_id")
                    if tid:
                        papers = row.get("candidates_mapped")
                        if papers is None:
                            papers = batch
                        self._mark_mission_completed(str(tid), int(papers))
                self.search_tasks_completed += 1
                self._papers_retrieved_accum += batch
                self.papers_retrieved = self._papers_retrieved_accum
                self._refresh_mission_running()
            elif node == "merge_candidates":
                self.papers_retrieved = int(
                    update.get("candidates_retrieved_count")
                    or self._papers_retrieved_accum
                )
                self.papers_after_dedupe = len(update.get("candidates") or [])
            elif node == "grade_plan":
                self.grader_count = int(update.get("grader_count") or 0)
                self.grader_batches_total = int(update.get("grader_batches_total") or 0)
                self.grader_batches_done = 0
                self.graders_completed = 0
                self._grader_kept_accum = 0
            elif node == "grader":
                self.graders_completed += 1
                self._grader_kept_accum += int(update.get("grader_shard_kept") or 0)
                self.papers_graded_kept = self._grader_kept_accum
            elif node == "merge_graded":
                self.papers_graded_kept = len(update.get("graded_kept") or [])
            elif node == "score_plan":
                self.scorer_count = int(update.get("scorer_count") or 0)
                self.scorer_batches_total = int(update.get("scorer_batches_total") or 0)
                self.scorer_batches_done = 0
                self.scorers_completed = 0
                self._scorer_done_accum = 0
            elif node == "scorer":
                self.scorers_completed += 1
                self._scorer_done_accum += int(update.get("scorer_shard_scored") or 0)
                self.papers_scored = self._scorer_done_accum
            elif node == "merge_scored":
                self.papers_scored = len(update.get("scored") or [])
            elif node == "ds_collector_plan":
                tasks = update.get("search_tasks") or []
                if tasks:
                    self.search_tasks_planned = len(tasks)
                    self.searcher_count = int(
                        update.get("searcher_count") or len(tasks)
                    )
                    self.search_tasks_completed = 0
                    self._papers_retrieved_accum = 0
                    self.papers_retrieved = 0
                    self.papers_after_dedupe = 0
                    self._search_missions = [
                        self._mission_from_task(t) for t in tasks if isinstance(t, dict)
                    ]
        elif team == "team2":
            if node == "results_manager_plan":
                tasks = update.get("analysis_tasks") or []
                self.analysis_tasks_planned = len(tasks)
                self.papers_selected_total = sum(
                    int(t.get("paper_count") or 0) for t in tasks if isinstance(t, dict)
                )
            elif node == "researcher":
                self.researchers_completed += 1
                analyses = update.get("paper_analyses") or update.get("analyses")
                if isinstance(analyses, list):
                    for row in analyses:
                        if isinstance(row, dict) and row.get("candidate_id"):
                            self._analyses_by_id[str(row["candidate_id"])] = row
                    self.papers_analyzed = len(self._analyses_by_id)
                for row in update.get("failed_tasks") or []:
                    if isinstance(row, dict):
                        self._failed_tasks.append(row)
            elif node == "merge_analyses":
                merged = update.get("paper_analyses") or update.get("analyses")
                if isinstance(merged, list):
                    for row in merged:
                        if isinstance(row, dict) and row.get("candidate_id"):
                            self._analyses_by_id[str(row["candidate_id"])] = row
                    self.papers_analyzed = len(self._analyses_by_id)

    def accumulated_team2(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Merged paper analyses and fetch failures seen so far in Team 2."""

        return list(self._analyses_by_id.values()), list(self._failed_tasks)

    def to_progress(self) -> RunProgress:
        return {
            "team": self.team,  # type: ignore[typeddict-item]
            "agent_id": self.agent_id,
            "agent_label": self.agent_label,
            "detail": self.detail,
            "search_tasks_planned": self.search_tasks_planned,
            "searcher_count": self.searcher_count,
            "search_tasks_completed": self.search_tasks_completed,
            "papers_retrieved": self.papers_retrieved,
            "papers_after_dedupe": self.papers_after_dedupe,
            "papers_graded_kept": self.papers_graded_kept,
            "papers_scored": self.papers_scored,
            "grader_count": self.grader_count,
            "graders_completed": self.graders_completed,
            "grader_batches_total": self.grader_batches_total,
            "grader_batches_done": self.grader_batches_done,
            "scorer_count": self.scorer_count,
            "scorers_completed": self.scorers_completed,
            "scorer_batches_total": self.scorer_batches_total,
            "scorer_batches_done": self.scorer_batches_done,
            "analysis_tasks_planned": self.analysis_tasks_planned,
            "researchers_completed": self.researchers_completed,
            "papers_analyzed": self.papers_analyzed,
            "search_diagnostics": list(self.search_diagnostics),
            "search_missions": list(self._search_missions),
            "updated_at": iso_now(),
        }


def iter_stream_node_updates(chunk: Any) -> list[tuple[str, dict[str, Any]]]:
    """
    Normalize LangGraph ``stream(..., stream_mode='updates', subgraphs=True)`` chunks.

    Yields ``(node_name, state_update)`` pairs for inner subgraph nodes when possible.
    """

    out: list[tuple[str, dict[str, Any]]] = []

    def _walk(obj: Any, depth: int = 0) -> None:
        if depth > 4:
            return
        if isinstance(obj, tuple) and len(obj) == 2:
            _walk(obj[1], depth + 1)
            return
        if not isinstance(obj, dict):
            return
        known_nodes = set(_TEAM1_LABELS) | set(_TEAM2_LABELS) | {"setup", "execute"}
        node_keys = [k for k in obj if k in known_nodes or k in _TEAM1_LABELS or k in _TEAM2_LABELS]
        if node_keys and all(isinstance(obj[k], dict) for k in node_keys):
            for name in node_keys:
                upd = obj.get(name)
                if isinstance(upd, dict):
                    if name in ("setup", "execute") and any(
                        isinstance(v, dict) for v in upd.values()
                    ):
                        _walk(upd, depth + 1)
                    else:
                        out.append((name, upd))
            return
        for key, val in obj.items():
            if isinstance(val, dict):
                if key in _TEAM1_LABELS or key in _TEAM2_LABELS:
                    out.append((key, val))
                else:
                    _walk(val, depth + 1)

    _walk(chunk)
    return out


def team_for_graph_node(node: str) -> str:
    if node in _TEAM1_LABELS or node in ("setup", "execute"):
        return "team1"
    if node in _TEAM2_LABELS:
        return "team2"
    return "conductor"
