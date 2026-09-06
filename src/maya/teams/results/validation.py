"""
Validate Team 2 inputs: ``ResearchReport``, G3 resume, and ``ResultsReport`` shape.

All validators raise ``ValueError`` with a short message on failure.
"""

from __future__ import annotations

from maya.config import get_g3_max_paper_selection, get_max_papers_to_analyze, is_team2_enabled
from maya.teams.research.schemas.types import (
    ResearchReport,
    ResearchReportStatus,
    ScoredPaper,
)
from maya.teams.research.validation import validate_extraction_scheme
from maya.teams.results.schemas.types import (
    FailedAnalysisTask,
    G3ResumePayload,
    PaperAnalysis,
    PaperAnalysisStatus,
    ResultsReport,
    ResultsReportStatus,
    Team2Phase,
    derive_selected_papers,
    sort_papers_by_relevance,
)

_VALID_RESEARCH_STATUSES: frozenset[ResearchReportStatus] = frozenset(
    {"ok", "partial", "no_results"}
)
_VALID_RESULTS_STATUSES: frozenset[ResultsReportStatus] = frozenset(
    {"ok", "partial", "no_papers", "skipped"}
)
_VALID_ANALYSIS_STATUSES: frozenset[PaperAnalysisStatus] = frozenset(
    {"ok", "partial", "failed"}
)


def should_skip_team2_setup(report: ResearchReport) -> bool:
    """
    Return True when Team 2 should skip G3 and finish with ``skipped`` status.

    Applies when Team 1 had no search hits and nothing to offer at G3.
    """

    stats = report.get("stats") or {}
    retrieved = int(stats.get("candidates_after_dedupe") or 0)
    papers = report.get("papers") or []
    previews = report.get("retrieved_papers") or []
    if papers or previews or retrieved > 0:
        return False
    return True


def validate_research_report(report: ResearchReport) -> None:
    """
    Check that a Team 1 ``ResearchReport`` is usable as Team 2 entry.

    Does not require non-empty ``papers`` (that case is handled by skip logic).
    """

    status = report.get("status")
    if status not in _VALID_RESEARCH_STATUSES:
        raise ValueError(
            f"research_report.status must be one of {sorted(_VALID_RESEARCH_STATUSES)}"
        )

    user_prompt = (report.get("user_prompt") or "").strip()
    if not user_prompt:
        raise ValueError("research_report must include a non-empty user_prompt")

    if report.get("extraction_scheme") is None:
        raise ValueError("research_report must include extraction_scheme")
    validate_extraction_scheme(report["extraction_scheme"])

    if report.get("relevance_form") is None:
        raise ValueError("research_report must include relevance_form")

    criteria = (report.get("relevance_form") or {}).get("criteria") or []
    if not criteria:
        raise ValueError("research_report.relevance_form must have at least one criterion")

    for paper in report.get("papers") or []:
        _validate_scored_paper_shape(paper)


def _validate_scored_paper_shape(paper: ScoredPaper) -> None:
    candidate = paper.get("candidate")
    if not candidate:
        raise ValueError("each ScoredPaper must include candidate")
    cid = (candidate.get("candidate_id") or "").strip()
    if not cid:
        raise ValueError("each candidate must have a non-empty candidate_id")
    title = (candidate.get("title") or "").strip()
    if not title:
        raise ValueError(f"candidate {cid} must have a non-empty title")


def build_papers_offered(
    report: ResearchReport,
    *,
    max_papers: int | None = None,
) -> list[ScoredPaper]:
    """
    Top papers by Team 1 relevance score for the G3 UI (capped).

    Args:
        report: Validated research report.
        max_papers: Override ``MAYA_MAX_PAPERS_TO_ANALYZE`` (``0`` = unlimited).
    """

    cap = max_papers if max_papers is not None else get_max_papers_to_analyze()
    if cap is not None and cap < 1:
        cap = None
    papers = list(report.get("papers") or [])
    if not papers:
        from maya.teams.research.retrieved_papers import (
            entry_to_scored_paper,
        )

        papers = [
            entry_to_scored_paper(entry)
            for entry in (report.get("retrieved_papers") or [])
        ]
    ranked = sort_papers_by_relevance(papers)
    if cap is None:
        return ranked
    return ranked[:cap]


def _offered_id_set(
    papers_offered: list[ScoredPaper],
    research_report: ResearchReport | None = None,
) -> set[str]:
    """Ids the user may select at G3."""

    ids = {p["candidate"]["candidate_id"] for p in papers_offered}
    if research_report is not None:
        for paper in research_report.get("papers") or []:
            ids.add(paper["candidate"]["candidate_id"])
        for entry in research_report.get("retrieved_papers") or []:
            cand = entry.get("candidate") or {}
            cid = cand.get("candidate_id")
            if cid:
                ids.add(cid)
    return ids


def validate_g3_resume(
    payload: G3ResumePayload,
    papers_offered: list[ScoredPaper],
    *,
    research_report: ResearchReport | None = None,
    max_selection: int | None = None,
) -> None:
    """
    Validate G3 resume before continuing to execute.

    Selected ids must appear in ``papers_offered`` (or full report if provided).
    """

    if not payload.get("confirmed"):
        raise ValueError("G3 resume must have confirmed=true")

    if not is_team2_enabled():
        raise ValueError(
            "Paper analysis is disabled (set MAYA_TEAM2_ENABLED=1 to enable Team 2 / G3)"
        )

    selected_ids = payload.get("selected_candidate_ids") or []
    if len(selected_ids) < 1:
        raise ValueError("select at least one paper at G3")

    cap = max_selection if max_selection is not None else get_g3_max_paper_selection()
    if cap is not None and cap < 1:
        cap = None
    if cap is not None and len(selected_ids) > cap:
        raise ValueError(
            f"at most {cap} papers may be selected at G3 (MAYA_MAX_PAPERS_TO_ANALYZE)"
        )

    upload_papers = payload.get("upload_scored_papers") or []
    upload_ids = {
        p["candidate"]["candidate_id"]
        for p in upload_papers
        if p.get("candidate", {}).get("candidate_id")
    }
    allowed = _offered_id_set(papers_offered, research_report) | upload_ids
    seen: set[str] = set()
    for cid in selected_ids:
        cid = str(cid).strip()
        if not cid:
            raise ValueError("selected_candidate_ids must not contain empty strings")
        if cid in seen:
            raise ValueError(f"duplicate selected_candidate_id: {cid}")
        seen.add(cid)
        if cid not in allowed:
            raise ValueError(f"unknown or unavailable candidate_id at G3: {cid}")


def apply_g3_resume_fields(
    payload: G3ResumePayload,
    papers_offered: list[ScoredPaper],
    research_report: ResearchReport,
) -> dict[str, object]:
    """
    Return state field updates after a valid G3 resume.

    Derives ``selected_papers`` from the full report so order follows G3 ids.
    """

    validate_g3_resume(
        payload,
        papers_offered,
        research_report=research_report,
    )
    from maya.teams.research.retrieved_papers import all_selectable_papers

    all_papers = all_selectable_papers(research_report)
    upload_by_id = {
        p["candidate"]["candidate_id"]: p
        for p in (payload.get("upload_scored_papers") or [])
        if p.get("candidate", {}).get("candidate_id")
    }
    all_papers = all_papers + [
        p for cid, p in upload_by_id.items() if cid not in {x["candidate"]["candidate_id"] for x in all_papers}
    ]
    selected = derive_selected_papers(
        all_papers, list(payload["selected_candidate_ids"])
    )
    if len(selected) != len(payload["selected_candidate_ids"]):
        raise ValueError(
            "one or more selected papers were not found in research_report or uploads"
        )

    out: dict[str, object] = {
        "selected_candidate_ids": list(payload["selected_candidate_ids"]),
        "selected_papers": selected,
        "phase": "execute",
    }
    upload_fulltext = payload.get("user_upload_fulltext")
    if upload_fulltext:
        out["user_upload_fulltext"] = upload_fulltext
    upload_paths = payload.get("user_upload_pdf_paths")
    if upload_paths:
        out["user_upload_pdf_paths"] = upload_paths
    return out


def apply_prepare_fields(
    report: ResearchReport,
    *,
    max_papers: int | None = None,
) -> dict[str, object]:
    """
    Return state updates after validating input and building G3 offer list.

    If setup should be skipped, sets ``phase`` to ``done`` (caller builds skipped report).
    """

    validate_research_report(report)
    if should_skip_team2_setup(report):
        return {
            "research_report": report,
            "papers_offered": [],
            "phase": "done",
        }

    offered = build_papers_offered(report, max_papers=max_papers)
    return {
        "research_report": report,
        "papers_offered": offered,
        "phase": "await_g3",
    }


def validate_results_report(report: ResultsReport) -> None:
    """Basic shape check for a finalized ``ResultsReport``."""

    status = report.get("status")
    if status not in _VALID_RESULTS_STATUSES:
        raise ValueError(
            f"ResultsReport.status must be one of {sorted(_VALID_RESULTS_STATUSES)}"
        )

    if not (report.get("user_prompt") or "").strip():
        raise ValueError("ResultsReport must include user_prompt")

    ranked = report.get("ranked_papers") or []
    ranks = [entry.get("rank") for entry in ranked]
    if ranks and sorted(ranks) != list(range(1, len(ranks) + 1)):
        raise ValueError("ranked_papers ranks must be 1..N without gaps")

    stats = report.get("stats")
    if stats is None:
        raise ValueError("ResultsReport must include stats")


def compute_results_report_status(
    paper_analyses: list[PaperAnalysis],
    failed_tasks: list[FailedAnalysisTask],
) -> ResultsReportStatus:
    """
    Determine ``ResultsReport.status`` from analysis outcomes (§E.4).

    Used by the Draft generator in Phase 4; provided here for tests and consistency.
    """

    ok_count = sum(1 for a in paper_analyses if a.get("analysis_status") == "ok")
    partial_count = sum(
        1 for a in paper_analyses if a.get("analysis_status") == "partial"
    )
    usable = ok_count + partial_count

    if usable < 1:
        return "no_papers"
    if failed_tasks or partial_count > 0:
        return "partial"
    return "ok"


def validate_phase_transition(current: Team2Phase, new: Team2Phase) -> None:
    """Optional guard for allowed phase changes."""

    allowed: dict[Team2Phase, list[Team2Phase]] = {
        "prepare": ["await_g3", "done"],
        "await_g3": ["execute"],
        "execute": ["done"],
        "done": [],
    }
    if new not in allowed.get(current, []):
        raise ValueError(f"invalid phase transition: {current} -> {new}")
