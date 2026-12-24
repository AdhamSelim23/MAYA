"""
Draft generator — synthesize ``ResultsReport`` from paper analyses.
"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from maya.teams.research.schemas.types import ResearchReport
from maya.teams.results.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
    usage_patch,
)
from maya.teams.results.fulltext_access import access_from_analysis, no_highlights_reason
from maya.teams.results.paper_views import build_paper_views
from maya.teams.results.schemas.types import (
    FailedAnalysisTask,
    PaperAnalysis,
    PaperAnalysisSummary,
    RankedPaperEntry,
    ResultsReport,
    ResultsReportStats,
    Team2State,
)
from maya.teams.results.validation import compute_results_report_status

DRAFT_SYSTEM = SystemMessage(
    content=(
        "You are the Draft Generator for academic literature results. "
        "Synthesize findings across analyzed papers and rank them using the evidence provided. "
        "Respond with JSON only:\n"
        "{\n"
        '  "draft_markdown": "## Results\\n\\n...(markdown synthesis)",\n'
        '  "ranked_papers": [\n'
        "    {\n"
        '      "candidate_id": "...",\n'
        '      "brief_descriptor": "one line",\n'
        '      "rank_reason": "grounded in highlights",\n'
        '      "results_rank_score": 0.0\n'
        "    }\n"
        "  ],\n"
        '  "notes_for_conductor": "short note on gaps or re-ranking"\n'
        "}\n"
        "Rules:\n"
        "- ranked_papers ordered best-first; results_rank_score 0.0-1.0.\n"
        "- rank_reason must cite highlight evidence.\n"
        "- fulltext_access abstract_only means only the abstract was read: say so in rank_reason "
        "and draft_markdown, and never describe that paper as read in full.\n"
        "- Include every analyzed candidate_id with status ok or partial.\n"
        "- draft_markdown: themes, methods, gaps, limitations."
    )
)


def _draft_payload(
    analyses: list[PaperAnalysis],
    research_report: ResearchReport,
    failed_tasks: list[FailedAnalysisTask],
) -> str:
    """Build user JSON for the Draft generator."""

    papers = []
    for analysis in analyses:
        if analysis.get("analysis_status") == "failed":
            continue
        sp = analysis["scored_paper"]
        papers.append(
            {
                "candidate_id": analysis["candidate_id"],
                "title": sp["candidate"]["title"],
                "team1_relevance_score": sp.get("relevance_score"),
                "executive_summary": analysis.get("executive_summary"),
                "highlights": analysis.get("highlights") or [],
                "analysis_status": analysis.get("analysis_status"),
                "fulltext_access": access_from_analysis(analysis),
            }
        )

    return json.dumps(
        {
            "user_prompt": research_report.get("user_prompt"),
            "relevance_form": research_report.get("relevance_form"),
            "extraction_scheme": research_report.get("extraction_scheme"),
            "team1_notes": research_report.get("notes_for_conductor"),
            "papers": papers,
            "failed_tasks": failed_tasks,
        },
        indent=2,
    )


def _ranked_entry_from_analysis(
    rank: int,
    analysis: PaperAnalysis,
    *,
    rank_reason: str | None = None,
    results_score: float | None = None,
) -> RankedPaperEntry:
    sp = analysis["scored_paper"]
    team1 = float(sp.get("relevance_score", 0))
    score = team1 if results_score is None else results_score
    entry: RankedPaperEntry = {
        "rank": rank,
        "candidate_id": analysis["candidate_id"],
        "title": sp["candidate"]["title"],
        "brief_descriptor": (analysis.get("executive_summary") or "")[:120],
        "rank_reason": rank_reason or "Ranked by analysis quality and Team 1 score.",
        "team1_relevance_score": team1,
        "results_rank_score": score,
        "highlight_count": len(analysis.get("highlights") or []),
        "analysis_status": analysis.get("analysis_status") or "partial",
    }
    access = access_from_analysis(analysis)
    if access != "full_pdf":
        entry["fulltext_access"] = access  # type: ignore[typeddict-item]
    reason = no_highlights_reason(analysis)
    if reason:
        entry["no_highlights_reason"] = reason  # type: ignore[typeddict-item]
    return entry


def _dedupe_analyses(analyses: list[PaperAnalysis]) -> list[PaperAnalysis]:
    """One analysis per ``candidate_id`` (later entry wins)."""

    by_id: dict[str, PaperAnalysis] = {}
    for analysis in analyses:
        cid = (analysis.get("candidate_id") or "").strip()
        if cid:
            by_id[cid] = analysis
    return list(by_id.values())


def _fallback_ranked_entries(analyses: list[PaperAnalysis]) -> list[RankedPaperEntry]:
    """Rank by Team 1 score when LLM output is unusable."""

    usable = [
        a for a in _dedupe_analyses(analyses) if a.get("analysis_status") in ("ok", "partial")
    ]
    usable.sort(
        key=lambda a: (
            float(a["scored_paper"].get("relevance_score", 0)),
            len(a.get("highlights") or []),
        ),
        reverse=True,
    )
    return [
        _ranked_entry_from_analysis(
            rank,
            analysis,
            rank_reason="Fallback rank by Team 1 relevance score.",
        )
        for rank, analysis in enumerate(usable, start=1)
    ]


def build_incremental_results_report(
    *,
    research_report: ResearchReport,
    paper_analyses: list[PaperAnalysis],
    failed_tasks: list[FailedAnalysisTask] | None = None,
    papers_selected: int = 0,
    fulltext_cache: dict | None = None,
) -> ResultsReport:
    """
    Lightweight results snapshot while Team 2 researchers are still running.

    Omits the expensive draft LLM; ranked list uses completed analyses only.
    """

    analyses = _dedupe_analyses(list(paper_analyses))
    failed_tasks = list(failed_tasks or [])
    usable = [a for a in analyses if a.get("analysis_status") in ("ok", "partial")]
    ranked = _fallback_ranked_entries(analyses)
    total = papers_selected or max(len(analyses), len(ranked))
    done = len(usable)

    summaries: list[PaperAnalysisSummary] = [
        {
            "candidate_id": a["candidate_id"],
            "executive_summary": a.get("executive_summary") or "",
            "highlight_count": len(a.get("highlights") or []),
        }
        for a in usable
    ]

    state_stub: Team2State = {
        "research_report": research_report,
        "papers_offered": [],
        "selected_candidate_ids": [a["candidate_id"] for a in analyses],
        "analysis_tasks": [],
        "fulltext_cache": fulltext_cache or {},
    }
    stats = _build_stats(state_stub, analyses, failed_tasks, 0)
    stats["papers_selected"] = total

    status = compute_results_report_status(analyses, failed_tasks)
    draft_md = (
        f"## Results (in progress)\n\n"
        f"**{done}** of **{total}** selected papers analyzed so far. "
        f"More results will appear as researchers finish.\n"
    )
    if done < 1:
        draft_md = (
            "## Results (in progress)\n\n"
            "Analysis has started; waiting for the first paper to complete.\n"
        )

    report: ResultsReport = {
        "status": status if done else "partial",
        "user_prompt": research_report.get("user_prompt") or "",
        "source_research_status": research_report.get("status") or "ok",
        "selected_candidate_ids": [a["candidate_id"] for a in analyses],
        "papers_analyzed_count": len(summaries),
        "ranked_papers": ranked,
        "draft_markdown": draft_md,
        "paper_analyses_summary": summaries,
        "stats": stats,
        "failed_tasks": failed_tasks,
        "notes_for_conductor": f"Incremental snapshot: {done}/{total} papers ready.",
        "incremental": True,
    }
    # Rebuilt after every step of the run, so it must stay fast: no online lookups.
    paper_views = build_paper_views(
        analyses, fulltext_cache or {}, rank_order=None, find_pdf_links=False
    )
    if paper_views:
        report["paper_views"] = paper_views
    return report


def _build_stats(
    state: Team2State,
    analyses: list[PaperAnalysis],
    failed_tasks: list[FailedAnalysisTask],
    tasks_planned: int,
) -> ResultsReportStats:
    offered = len(state.get("papers_offered") or [])
    selected = len(state.get("selected_candidate_ids") or [])
    ok = sum(1 for a in analyses if a.get("analysis_status") == "ok")
    partial = sum(1 for a in analyses if a.get("analysis_status") == "partial")
    failed = sum(1 for a in analyses if a.get("analysis_status") == "failed")
    total_hl = sum(len(a.get("highlights") or []) for a in analyses)

    return {
        "papers_offered": offered,
        "papers_selected": selected,
        "analysis_tasks_planned": tasks_planned,
        "analysis_tasks_failed": len({f["task_id"] for f in failed_tasks if f.get("task_id")}),
        "papers_analyzed_ok": ok,
        "papers_analyzed_partial": partial,
        "papers_analyzed_failed": failed,
        "total_highlights": total_hl,
    }


def generate_draft_content(
    analyses: list[PaperAnalysis],
    research_report: ResearchReport,
    failed_tasks: list[FailedAnalysisTask],
    *,
    model=None,
) -> tuple[str, list[RankedPaperEntry], str, list]:
    """
    LLM draft + ranked list. Falls back to Team 1 ordering on parse failure.
    """

    usable = [a for a in analyses if a.get("analysis_status") in ("ok", "partial")]
    if not usable:
        return (
            "## Results\n\nNo papers were successfully analyzed.",
            [],
            "No usable full-text analyses.",
            [],
        )

    llm = model or make_chat_model()
    try:
        data, usage_events = invoke_json_with_retry(
            llm,
            [
                DRAFT_SYSTEM,
                HumanMessage(content=_draft_payload(analyses, research_report, failed_tasks)),
            ],
            agent_id="draft_generator",
            team="team2",
        )
    except ValueError:
        return (
            "## Results\n\n(Draft generation failed; see ranked list.)",
            _fallback_ranked_entries(analyses),
            "Draft LLM JSON failed; used Team 1 score fallback.",
            [],
        )

    draft_md = str(data.get("draft_markdown") or "").strip()
    notes = str(data.get("notes_for_conductor") or "").strip()
    ranked_raw = data.get("ranked_papers")
    if not isinstance(ranked_raw, list):
        return (
            draft_md or "## Results",
            _fallback_ranked_entries(analyses),
            notes or "ranked_papers missing; fallback ranking used.",
            usage_events,
        )

    by_id = {a["candidate_id"]: a for a in usable}
    entries: list[RankedPaperEntry] = []
    for index, row in enumerate(ranked_raw, start=1):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("candidate_id") or "").strip()
        analysis = by_id.get(cid)
        if not analysis:
            continue
        sp = analysis["scored_paper"]
        team1 = float(sp.get("relevance_score", 0))
        try:
            results_score = float(row.get("results_rank_score", team1))
        except (TypeError, ValueError):
            results_score = team1
        entry = _ranked_entry_from_analysis(
            index,
            analysis,
            rank_reason=str(row.get("rank_reason") or ""),
            results_score=results_score,
        )
        entry["brief_descriptor"] = str(row.get("brief_descriptor") or "")[:200]
        entries.append(entry)

    if not entries:
        entries = _fallback_ranked_entries(analyses)
        if not notes:
            notes = "Empty ranked_papers from LLM; fallback ranking used."

    # Re-number ranks after filtering
    for i, entry in enumerate(entries, start=1):
        entry["rank"] = i

    return draft_md or "## Results", entries, notes, usage_events


def build_results_report(
    state: Team2State,
    *,
    model=None,
    draft_content: tuple[str, list[RankedPaperEntry], str] | None = None,
) -> ResultsReport:
    """Assemble ``ResultsReport`` from current state (after draft content is ready)."""

    research_report = state.get("research_report")
    if not research_report:
        raise ValueError("research_report required for results report")

    analyses = _dedupe_analyses(list(state.get("paper_analyses") or []))
    failed_tasks = list(state.get("failed_tasks") or [])
    tasks = list(state.get("analysis_tasks") or [])
    selected_ids = list(state.get("selected_candidate_ids") or [])

    if draft_content is not None:
        draft_md, ranked, notes = draft_content
    else:
        draft_md, ranked, notes, _ = generate_draft_content(
            analyses, research_report, failed_tasks, model=model
        )

    summaries: list[PaperAnalysisSummary] = [
        {
            "candidate_id": a["candidate_id"],
            "executive_summary": a.get("executive_summary") or "",
            "highlight_count": len(a.get("highlights") or []),
        }
        for a in analyses
        if a.get("analysis_status") in ("ok", "partial")
    ]

    status = compute_results_report_status(analyses, failed_tasks)
    stats = _build_stats(state, analyses, failed_tasks, len(tasks))
    rank_order = [str(r.get("candidate_id") or "") for r in ranked]
    fulltext_cache = dict(state.get("fulltext_cache") or {})
    paper_views = build_paper_views(
        analyses,
        fulltext_cache,
        rank_order=rank_order,
    )

    report: ResultsReport = {
        "status": status,
        "user_prompt": research_report.get("user_prompt") or "",
        "source_research_status": research_report.get("status") or "ok",
        "selected_candidate_ids": selected_ids,
        "papers_analyzed_count": len(summaries),
        "ranked_papers": ranked,
        "draft_markdown": draft_md,
        "paper_analyses_summary": summaries,
        "stats": stats,
        "failed_tasks": failed_tasks,
        "notes_for_conductor": notes,
    }
    if paper_views:
        report["paper_views"] = paper_views
    return report


def run_draft_generator(
    state: Team2State,
    *,
    model=None,
) -> dict[str, object]:
    """Execute subgraph exit: build ``team_report`` and mark phase done."""

    research_report = state.get("research_report")
    if not research_report:
        raise ValueError("research_report required for results report")

    analyses = _dedupe_analyses(list(state.get("paper_analyses") or []))
    failed_tasks = list(state.get("failed_tasks") or [])

    draft_md, ranked, notes, usage_events = generate_draft_content(
        analyses, research_report, failed_tasks, model=model
    )
    report = build_results_report(
        state,
        model=model,
        draft_content=(draft_md, ranked, notes),
    )

    return {
        "team_report": report,
        "phase": "done",
        **usage_patch(usage_events),
    }
