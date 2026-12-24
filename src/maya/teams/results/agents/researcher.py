"""
Researcher agent — fetch full text, LLM highlights, validate via highlight tool.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from maya.config import alpha_sequential_fulltext, researcher_fulltext_unlimited
from maya.llm_budget import json_dumps_compact
from maya.safe_errors import report
from maya.teams.research.schemas.types import ResearchReport, ScoredPaper
from maya.teams.results.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
    usage_patch,
)
from maya.teams.results.fulltext_access import (
    FulltextAccess,
    classify_fetch_error,
    is_abstract_source,
)
from maya.teams.results.highlight_targets import highlight_targets_for_document
from maya.teams.results.mcp.fetch import ToolCaller, fetch_paper_fulltext_sync
from maya.teams.results.mcp.highlight_tool import highlight_sections
from maya.teams.results.researcher_chunks import (
    needs_multi_pass_analysis,
    split_document_into_researcher_chunks,
)
from maya.teams.results.schemas.types import (
    AnalysisTask,
    FailedAnalysisTask,
    FullPaperDocument,
    PaperAnalysis,
    Team2State,
)


def _researcher_system(
    *,
    min_highlights: int,
    max_highlights: int,
    abstract_only: bool,
    pass_index: int | None = None,
    pass_total: int | None = None,
) -> SystemMessage:
    if abstract_only:
        return ABSTRACT_RESEARCHER_SYSTEM

    pass_note = ""
    if pass_total and pass_total > 1 and pass_index:
        pass_note = (
            f"\nThis message is part {pass_index} of {pass_total} of the paper. "
            "Only the sections listed in full_text belong to this part. "
            "Extract highlights only from those sections.\n"
        )

    return SystemMessage(
        content=(
            "You are the Researcher for academic literature results. "
            "Read the full paper text and identify passages relevant to the user's question. "
            f"{pass_note}"
            "Respond with JSON only:\n"
            "{\n"
            '  "executive_summary": "2-4 sentences grounded in the paper",\n'
            '  "sections_read": ["section_id", ...],\n'
            '  "highlights": [\n'
            "    {\n"
            '      "section_id": "sec_p3",\n'
            '      "quote": "exact substring from that section",\n'
            '      "what_it_is": "factual label",\n'
            '      "why_relevant": "tie to user question and rubric"\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "Rules:\n"
            "- quotes MUST be exact substrings from the provided section text "
            "(copy-paste; do not paraphrase or normalize whitespace).\n"
            f"- Target {min_highlights}-{max_highlights} highlights for "
            f"{'this part of the paper' if pass_total and pass_total > 1 else 'this paper'} "
            "(about 1-2 per page section when relevant evidence exists).\n"
            "- Spread highlights across page sections; include at least one per page "
            "section that contains relevant material.\n"
            "- Prefer distinct findings, methods, results, and limitations rather than "
            "repeating the same point.\n"
            "- Do not invent findings not present in the full text.\n"
            "- sections_read: ids of sections you used."
        )
    )


ABSTRACT_RESEARCHER_SYSTEM = SystemMessage(
    content=(
        "You are the Researcher for academic literature results. "
        "Only the paper ABSTRACT is available (full PDF could not be retrieved). "
        "Analyze what the abstract states and identify relevant passages. "
        "Respond with JSON only:\n"
        "{\n"
        '  "executive_summary": "2-4 sentences grounded in the abstract",\n'
        '  "sections_read": ["sec_abstract"],\n'
        '  "highlights": [\n'
        "    {\n"
        '      "section_id": "sec_abstract",\n'
        '      "quote": "exact substring from the abstract",\n'
        '      "what_it_is": "factual label",\n'
        '      "why_relevant": "tie to user question; note limitations of abstract-only evidence"\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Rules:\n"
        "- quotes MUST be exact substrings from the abstract text.\n"
        "- Prefer 1-4 highlights when the abstract supports them.\n"
        "- Do not invent methods or results not stated in the abstract.\n"
        "- State in why_relevant when conclusions are limited to abstract-level evidence."
    )
)


def format_document_for_llm(document: FullPaperDocument) -> str:
    """Build a readable text block from all sections in ``document`` (no truncation)."""

    sections = sorted(
        list(document.get("sections") or []),
        key=lambda section: section.get("order", 0),
    )
    if not sections:
        return ""

    parts: list[str] = []
    for section in sections:
        header = f"### [{section['section_id']}] {section['title']}\n"
        parts.append(header + (section.get("text") or ""))
    return "\n\n".join(parts)


def _as_abstract_document(document: FullPaperDocument) -> FullPaperDocument:
    """Put an abstract from the papers server in the one section the abstract prompt uses."""

    texts = dict.fromkeys(section["text"].strip() for section in document["sections"])
    return {
        **document,
        "sections": [
            {
                "section_id": "sec_abstract",
                "title": "Abstract",
                "text": "\n\n".join(text for text in texts if text),
                "order": 0,
            }
        ],
    }


def _abstract_document(scored_paper: ScoredPaper) -> FullPaperDocument | None:
    """Synthetic single-section document from Team 1 abstract."""

    candidate = scored_paper["candidate"]
    abstract = (candidate.get("abstract") or "").strip()
    if not abstract:
        return None

    return {
        "candidate_id": candidate["candidate_id"],
        "title": candidate.get("title") or "Paper",
        "source": "abstract",
        "sections": [
            {
                "section_id": "sec_abstract",
                "title": "Abstract",
                "text": abstract,
                "order": 0,
            }
        ],
    }


def _research_payload(
    scored_paper: ScoredPaper,
    document: FullPaperDocument,
    research_report: ResearchReport,
    *,
    abstract_only: bool = False,
    min_highlights: int | None = None,
    max_highlights: int | None = None,
    retry_note: str | None = None,
    pass_index: int | None = None,
    pass_total: int | None = None,
) -> str:
    """User message JSON for the Researcher LLM."""

    candidate = scored_paper["candidate"]
    paper_block: dict[str, Any] = {
        "candidate_id": candidate["candidate_id"],
        "title": candidate["title"],
        "abstract": (candidate.get("abstract") or "")[:1500],
        "team1_relevance_score": scored_paper.get("relevance_score"),
        "team1_rationale": (scored_paper.get("scorer_rationale") or "")[:500],
        "extracted": scored_paper.get("extracted"),
    }
    if abstract_only:
        paper_block["note"] = "Full PDF unavailable; analysis is limited to the abstract below."

    payload: dict[str, Any] = {
        "user_prompt": research_report.get("user_prompt"),
        "paper": paper_block,
        "full_text": format_document_for_llm(document),
    }
    if min_highlights is not None and max_highlights is not None:
        payload["highlight_targets"] = {
            "min": min_highlights,
            "max": max_highlights,
        }
    if retry_note:
        payload["retry_note"] = retry_note
    if pass_total and pass_total > 1 and pass_index:
        payload["pass"] = {"index": pass_index, "total": pass_total}
        payload["note"] = (
            f"Analyze only the sections in full_text (part {pass_index} of {pass_total})."
        )

    return json_dumps_compact(payload)


def _run_researcher_llm(
    scored_paper: ScoredPaper,
    document: FullPaperDocument,
    research_report: ResearchReport,
    *,
    abstract_only: bool = False,
    min_highlights: int | None = None,
    max_highlights: int | None = None,
    retry_note: str | None = None,
    pass_index: int | None = None,
    pass_total: int | None = None,
    model=None,
) -> tuple[dict[str, Any], list]:
    llm = model or make_chat_model()
    if min_highlights is None or max_highlights is None:
        min_highlights, max_highlights = highlight_targets_for_document(
            document,
            abstract_only=abstract_only,
        )
    system = _researcher_system(
        min_highlights=min_highlights,
        max_highlights=max_highlights,
        abstract_only=abstract_only,
        pass_index=pass_index,
        pass_total=pass_total,
    )
    return invoke_json_with_retry(
        llm,
        [
            system,
            HumanMessage(
                content=_research_payload(
                    scored_paper,
                    document,
                    research_report,
                    abstract_only=abstract_only,
                    min_highlights=min_highlights,
                    max_highlights=max_highlights,
                    retry_note=retry_note,
                    pass_index=pass_index,
                    pass_total=pass_total,
                )
            ),
        ],
        agent_id="researcher",
        team="team2",
        enforce_budget=True,
    )


def _merge_executive_summaries(summaries: list[str]) -> str:
    cleaned = [summary.strip() for summary in summaries if summary and summary.strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return " ".join(cleaned)


def _run_researcher_passes(
    scored_paper: ScoredPaper,
    document: FullPaperDocument,
    research_report: ResearchReport,
    *,
    abstract_only: bool = False,
    model=None,
) -> tuple[dict[str, Any], dict[str, Any], list]:
    """
    Run one or more Researcher LLM passes so every section is analyzed.

    Returns merged LLM JSON, merged highlight tool result, and usage events.
    """

    candidate_id = scored_paper["candidate"]["candidate_id"]
    usage_events: list = []
    chunks = split_document_into_researcher_chunks(document)
    pass_total = len(chunks)

    merged_highlights: list = []
    merged_summaries: list[str] = []
    merged_sections_read: list[str] = []
    seen_section_ids: set[str] = set()
    pass_results: list[tuple[int, FullPaperDocument, dict[str, Any], dict[str, Any]]] = []

    for pass_index, chunk in enumerate(chunks, start=1):
        min_highlights, max_highlights = highlight_targets_for_document(
            chunk,
            abstract_only=abstract_only,
        )
        try:
            data, usage = _run_researcher_llm(
                scored_paper,
                chunk,
                research_report,
                abstract_only=abstract_only,
                min_highlights=min_highlights,
                max_highlights=max_highlights,
                pass_index=pass_index,
                pass_total=pass_total,
                model=model,
            )
        except ValueError as exc:
            if pass_total == 1:
                raise
            data = {
                "executive_summary": "",
                "sections_read": [],
                "highlights": [],
                "error": report("paper analysis failed", exc),
            }
            usage = []
        usage_events.extend(usage)

        highlights_raw = data.get("highlights")
        if not isinstance(highlights_raw, list):
            highlights_raw = []

        tool_result = highlight_sections(
            {
                "candidate_id": candidate_id,
                "highlights": highlights_raw,
            },
            document,
        )
        pass_results.append((pass_index, chunk, data, tool_result))

        merged_highlights.extend(tool_result["highlights"])
        summary = str(data.get("executive_summary") or "").strip()
        if summary:
            merged_summaries.append(summary)
        for section_id in data.get("sections_read") or []:
            sid = str(section_id).strip()
            if sid and sid not in seen_section_ids:
                seen_section_ids.add(sid)
                merged_sections_read.append(sid)

    min_highlights, max_highlights = highlight_targets_for_document(
        document,
        abstract_only=abstract_only,
    )
    if (
        not abstract_only
        and pass_total > 1
        and len(merged_highlights) < min_highlights
        and pass_results
    ):
        weakest = min(pass_results, key=lambda item: len(item[3]["highlights"]))
        pass_index, chunk, _data, tool_result = weakest
        retry_note = (
            f"Only {len(merged_highlights)} highlights validated across {pass_total} parts; "
            f"need at least {min_highlights} (target up to {max_highlights}). "
            "Add more highlights with exact quotes from page sections in THIS part that "
            "lack coverage. Return the FULL highlights list for this part."
        )
        if tool_result.get("error_message"):
            retry_note += f" Validation issues: {tool_result['error_message']}"
        try:
            retry_data, retry_usage = _run_researcher_llm(
                scored_paper,
                chunk,
                research_report,
                abstract_only=False,
                min_highlights=min_highlights,
                max_highlights=max_highlights,
                retry_note=retry_note,
                pass_index=pass_index,
                pass_total=pass_total,
                model=model,
            )
            usage_events.extend(retry_usage)
            retry_highlights = retry_data.get("highlights")
            if isinstance(retry_highlights, list) and retry_highlights:
                retry_tool = highlight_sections(
                    {
                        "candidate_id": candidate_id,
                        "highlights": retry_highlights,
                    },
                    document,
                )
                existing_ids = {highlight.get("highlight_id") for highlight in merged_highlights}
                for highlight in retry_tool["highlights"]:
                    hid = highlight.get("highlight_id")
                    if hid not in existing_ids:
                        merged_highlights.append(highlight)
                        existing_ids.add(hid)
                retry_summary = str(retry_data.get("executive_summary") or "").strip()
                if retry_summary:
                    merged_summaries.append(retry_summary)
        except ValueError:
            pass

    merged_data = {
        "executive_summary": _merge_executive_summaries(merged_summaries),
        "sections_read": merged_sections_read,
        "highlights": merged_highlights,
    }
    merged_tool = {
        "highlights": merged_highlights,
        "error_message": None,
    }
    return merged_data, merged_tool, usage_events


def _analysis_from_llm(
    scored_paper: ScoredPaper,
    document: FullPaperDocument,
    data: dict[str, Any],
    tool_result: dict[str, Any],
    *,
    fulltext_access: FulltextAccess,
    fetch_error: str | None = None,
) -> PaperAnalysis:
    candidate_id = scored_paper["candidate"]["candidate_id"]
    summary = str(data.get("executive_summary") or "").strip()
    sections_read = [str(s) for s in (data.get("sections_read") or []) if str(s).strip()]
    highlights = tool_result["highlights"]

    if highlights:
        status = "ok"
        error_msg = None
    elif summary:
        status = "partial"
        error_msg = tool_result.get("error_message") or "no valid highlights recorded"
    else:
        status = "failed"
        error_msg = tool_result.get("error_message") or "analysis produced no usable output"

    analysis: PaperAnalysis = {
        "candidate_id": candidate_id,
        "scored_paper": scored_paper,
        "highlights": highlights,
        "executive_summary": summary,
        "sections_read": sections_read,
        "analysis_status": status,
        "fulltext_access": fulltext_access,
    }
    if fetch_error:
        analysis["fetch_error"] = fetch_error
    if error_msg:
        analysis["error"] = error_msg
    return analysis


def _analyze_with_document(
    scored_paper: ScoredPaper,
    document: FullPaperDocument,
    research_report: ResearchReport,
    *,
    fulltext_access: FulltextAccess,
    fetch_error: str | None = None,
    abstract_only: bool = False,
    model=None,
) -> tuple[PaperAnalysis, list]:
    candidate_id = scored_paper["candidate"]["candidate_id"]
    usage_events: list = []
    try:
        if needs_multi_pass_analysis(document) and not abstract_only:
            data, tool_result, usage_events = _run_researcher_passes(
                scored_paper,
                document,
                research_report,
                abstract_only=abstract_only,
                model=model,
            )
        else:
            min_highlights, max_highlights = highlight_targets_for_document(
                document,
                abstract_only=abstract_only,
            )
            data, usage_events = _run_researcher_llm(
                scored_paper,
                document,
                research_report,
                abstract_only=abstract_only,
                min_highlights=min_highlights,
                max_highlights=max_highlights,
                model=model,
            )
            highlights_raw = data.get("highlights")
            if not isinstance(highlights_raw, list):
                highlights_raw = []
            tool_result = highlight_sections(
                {
                    "candidate_id": candidate_id,
                    "highlights": highlights_raw,
                },
                document,
            )

            if (
                not abstract_only
                and fulltext_access == "full_pdf"
                and len(tool_result["highlights"]) < min_highlights
            ):
                retry_note = (
                    f"Only {len(tool_result['highlights'])} highlights validated; "
                    f"need at least {min_highlights} (target up to {max_highlights}). "
                    "Add more highlights with exact quotes from page sections that lack coverage. "
                    "Return the FULL highlights list (previous valid highlights plus new ones)."
                )
                if tool_result.get("error_message"):
                    retry_note += f" Validation issues: {tool_result['error_message']}"

                try:
                    retry_data, retry_usage = _run_researcher_llm(
                        scored_paper,
                        document,
                        research_report,
                        abstract_only=False,
                        min_highlights=min_highlights,
                        max_highlights=max_highlights,
                        retry_note=retry_note,
                        model=model,
                    )
                    usage_events.extend(retry_usage)
                    retry_highlights = retry_data.get("highlights")
                    if isinstance(retry_highlights, list) and retry_highlights:
                        data = retry_data
                        tool_result = highlight_sections(
                            {
                                "candidate_id": candidate_id,
                                "highlights": retry_highlights,
                            },
                            document,
                        )
                except ValueError:
                    pass
    except ValueError as exc:
        analysis: PaperAnalysis = {
            "candidate_id": candidate_id,
            "scored_paper": scored_paper,
            "highlights": [],
            "executive_summary": "",
            "sections_read": [],
            "analysis_status": "failed",
            "fulltext_access": fulltext_access,
            "error": report("paper analysis failed", exc),
        }
        if fetch_error:
            analysis["fetch_error"] = fetch_error
        return analysis, usage_events

    return (
        _analysis_from_llm(
            scored_paper,
            document,
            data,
            tool_result,
            fulltext_access=fulltext_access,
            fetch_error=fetch_error,
        ),
        usage_events,
    )


def analyze_paper(
    scored_paper: ScoredPaper,
    research_report: ResearchReport,
    *,
    tool_caller: ToolCaller | None = None,
    model=None,
    truncate: bool = True,
    user_upload_fulltext: dict[str, FullPaperDocument] | None = None,
    user_upload_pdf_paths: dict[str, str] | None = None,
) -> tuple[
    PaperAnalysis,
    FailedAnalysisTask | None,
    FullPaperDocument | None,
    list,
]:
    """
    Fetch full text and produce one ``PaperAnalysis``.

    When PDF fetch fails, falls back to abstract-only analysis when an abstract exists.
    An abstract returned by the papers server in place of full text is treated the same way.

    Returns:
        (analysis, optional task-level failure, optional cached document)
    """

    candidate_id = scored_paper["candidate"]["candidate_id"]
    source_db = (scored_paper["candidate"].get("source_db") or "").strip()
    upload_docs = user_upload_fulltext or {}
    upload_paths = user_upload_pdf_paths or {}

    if source_db == "user_upload":
        document = upload_docs.get(candidate_id)
        if document is None and candidate_id in upload_paths:
            from maya.teams.results.user_uploads import load_fullpaper_from_pdf_file

            document = load_fullpaper_from_pdf_file(
                upload_paths[candidate_id],
                candidate_id=candidate_id,
                title=scored_paper["candidate"].get("title") or "",
            )
        if document:
            analysis, usage_events = _analyze_with_document(
                scored_paper,
                document,
                research_report,
                fulltext_access="user_upload",
                model=model,
            )
            return analysis, None, document, usage_events
        return (
            {
                "candidate_id": candidate_id,
                "scored_paper": scored_paper,
                "highlights": [],
                "executive_summary": "",
                "sections_read": [],
                "analysis_status": "failed",
                "fulltext_access": "upload_missing",
                "error": "user upload full text not available on state",
            },
            None,
            None,
            [],
        )

    fetch = fetch_paper_fulltext_sync(
        scored_paper,
        tool_caller=tool_caller,
        truncate=truncate and not researcher_fulltext_unlimited(),
    )

    if fetch["error"] or not fetch["document"]:
        access = classify_fetch_error(fetch["error"])
        abstract_doc = _abstract_document(scored_paper)
        if abstract_doc:
            analysis, usage_events = _analyze_with_document(
                scored_paper,
                abstract_doc,
                research_report,
                fulltext_access="abstract_only",
                fetch_error=fetch["error"],
                abstract_only=True,
                model=model,
            )
            if analysis.get("analysis_status") in ("ok", "partial"):
                return analysis, None, abstract_doc, usage_events

        analysis = {
            "candidate_id": candidate_id,
            "scored_paper": scored_paper,
            "highlights": [],
            "executive_summary": "",
            "sections_read": [],
            "analysis_status": "failed",
            "fulltext_access": access,
            "fetch_error": fetch["error"] or "full text unavailable",
            "error": fetch["error"] or "full text unavailable",
        }
        failed: FailedAnalysisTask = {
            "task_id": "fetch",
            "candidate_id": candidate_id,
            "error": fetch["error"] or "full text unavailable",
            "retryable": bool(fetch.get("retryable")),
        }
        return analysis, failed, None, []

    document = fetch["document"]
    abstract_only = is_abstract_source(document.get("source"))
    if abstract_only:
        document = _as_abstract_document(document)
    analysis, usage_events = _analyze_with_document(
        scored_paper,
        document,
        research_report,
        fulltext_access="abstract_only" if abstract_only else "full_pdf",
        abstract_only=abstract_only,
        model=model,
    )
    return analysis, None, document, usage_events


def _unload_fulltext_document(document: FullPaperDocument | None) -> None:
    """Drop references to extracted PDF text so the next paper can load."""

    if document is None:
        return
    sections = document.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if isinstance(section, dict):
                section["text"] = ""
    document["sections"] = []


def run_researcher(
    state: Team2State,
    *,
    tool_caller: ToolCaller | None = None,
    model=None,
) -> dict[str, object]:
    """
    Run one ``AnalysisTask`` (papers listed in ``analysis_task``).

    Appends ``paper_analyses``, ``failed_tasks``, and ``fulltext_cache`` updates.
    """

    task: AnalysisTask | None = state.get("analysis_task")  # type: ignore[typeddict-item]
    if not task:
        raise ValueError("analysis_task is required on state for researcher node")

    research_report = state.get("research_report")
    if not research_report:
        raise ValueError("research_report required for researcher")

    selected = list(state.get("selected_papers") or [])
    by_id = {p["candidate"]["candidate_id"]: p for p in selected}
    upload_fulltext = dict(state.get("user_upload_fulltext") or {})
    upload_paths = dict(state.get("user_upload_pdf_paths") or {})
    retain_fulltext = not alpha_sequential_fulltext()

    analyses: list[PaperAnalysis] = []
    failures: list[FailedAnalysisTask] = []
    cache: dict[str, FullPaperDocument] = {}
    upload_evictions: dict[str, None] = {}
    all_usage: list = []

    for cid in task["candidate_ids"]:
        paper = by_id.get(cid)
        if not paper:
            failures.append(
                {
                    "task_id": task["task_id"],
                    "candidate_id": cid,
                    "error": f"paper {cid} not in selected_papers",
                    "retryable": False,
                }
            )
            continue

        upload_slice = {cid: upload_fulltext[cid]} if cid in upload_fulltext else None
        path_slice = {cid: upload_paths[cid]} if cid in upload_paths else None
        analysis, failed, document, usage_events = analyze_paper(
            paper,
            research_report,
            tool_caller=tool_caller,
            model=model,
            user_upload_fulltext=upload_slice,
            user_upload_pdf_paths=path_slice,
        )
        all_usage.extend(usage_events)
        analyses.append(analysis)
        if failed:
            failures.append({**failed, "task_id": task["task_id"]})
        if retain_fulltext and document:
            cache[cid] = document
        else:
            if cid in upload_fulltext:
                upload_evictions[cid] = None
                upload_fulltext.pop(cid, None)
            _unload_fulltext_document(document)

    update: dict[str, Any] = {
        "paper_analyses": analyses,
        **usage_patch(all_usage),
    }
    if failures:
        update["failed_tasks"] = failures
    if cache:
        update["fulltext_cache"] = cache
    if upload_evictions:
        update["user_upload_fulltext"] = upload_evictions
    return update


def run_researcher_sequential(
    state: Team2State,
    *,
    tool_caller: ToolCaller | None = None,
    model=None,
) -> dict[str, object]:
    """
    Alpha/public build: analyze every planned task one paper at a time.

    Full PDF text is not retained in graph state between papers.
    """

    tasks: list[AnalysisTask] = list(state.get("analysis_tasks") or [])
    if not tasks:
        return {}

    research_report = state.get("research_report")
    if not research_report:
        raise ValueError("research_report required for researcher")

    selected = list(state.get("selected_papers") or [])
    by_id = {p["candidate"]["candidate_id"]: p for p in selected}
    upload_paths = dict(state.get("user_upload_pdf_paths") or {})

    analyses: list[PaperAnalysis] = []
    failures: list[FailedAnalysisTask] = []
    upload_evictions: dict[str, None] = {
        cid: None for cid in dict(state.get("user_upload_fulltext") or {})
    }
    all_usage: list = []

    for task in tasks:
        for cid in task["candidate_ids"]:
            paper = by_id.get(cid)
            if not paper:
                failures.append(
                    {
                        "task_id": task["task_id"],
                        "candidate_id": cid,
                        "error": f"paper {cid} not in selected_papers",
                        "retryable": False,
                    }
                )
                continue

            path_slice = {cid: upload_paths[cid]} if cid in upload_paths else None
            analysis, failed, document, usage_events = analyze_paper(
                paper,
                research_report,
                tool_caller=tool_caller,
                model=model,
                user_upload_pdf_paths=path_slice,
            )
            all_usage.extend(usage_events)
            analyses.append(analysis)
            if failed:
                failures.append({**failed, "task_id": task["task_id"]})
            _unload_fulltext_document(document)

    update: dict[str, Any] = {
        "paper_analyses": analyses,
        **usage_patch(all_usage),
    }
    if failures:
        update["failed_tasks"] = failures
    if upload_evictions:
        update["user_upload_fulltext"] = upload_evictions
    return update
