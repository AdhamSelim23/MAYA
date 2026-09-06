"""
Build a PDF report for run token usage (prompt, settings, per-agent table).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from maya.conductor.run_report_pdf import _PdfWriter, _safe_text, _wrap_line
from maya.conductor.schemas.types import ConductorState
from maya.conductor.run_timing import (
    format_elapsed_minutes_seconds,
    resolve_search_elapsed_sec,
)
from maya.llm_usage import format_agent_token_source, format_run_token_source


def _format_num(value: Any) -> str:
    try:
        return f"{max(0, int(value)):,}"
    except (TypeError, ValueError):
        return "0"


def _team2_papers_count(state: dict[str, Any]) -> int:
    results = state.get("results_report") or {}
    stats = results.get("stats") if isinstance(results, dict) else {}
    if isinstance(stats, dict) and stats.get("papers_selected") is not None:
        try:
            return max(0, int(stats["papers_selected"]))
        except (TypeError, ValueError):
            pass
    selected = results.get("selected_candidate_ids") if isinstance(results, dict) else None
    if isinstance(selected, list) and selected:
        return len(selected)
    ranked = results.get("ranked_papers") if isinstance(results, dict) else None
    if isinstance(ranked, list):
        return len(ranked)
    run_summary = state.get("run_summary") or {}
    if isinstance(run_summary, dict) and run_summary.get("ranked_count") is not None:
        try:
            return max(0, int(run_summary["ranked_count"]))
        except (TypeError, ValueError):
            pass
    return 0


def build_token_usage_pdf(state: ConductorState | dict[str, Any]) -> bytes:
    """Render token usage summary into a PDF document."""

    writer = _PdfWriter()
    user_prompt = _safe_text(state.get("user_prompt") or "")
    deep_search = bool(state.get("deep_search_enabled"))
    team2_count = _team2_papers_count(state)
    usage = state.get("token_usage") or {}
    by_agent = list(usage.get("by_agent") or [])

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    thread_id = _safe_text(state.get("thread_id") or "")
    run_id = _safe_text(state.get("run_id") or "")

    writer.heading("MAYA Token Usage Report")
    writer.paragraph(f"Generated: {generated}")
    if thread_id:
        writer.paragraph(f"Thread id: {thread_id}")
    if run_id:
        writer.paragraph(f"Run id: {run_id}")

    writer.blank(6)
    writer.subheading("Input prompt")
    if user_prompt:
        for line in _wrap_line(user_prompt, width=88):
            writer.paragraph(line)
    else:
        writer.paragraph("(No prompt recorded.)")

    writer.blank(6)
    writer.subheading("Run settings")
    writer.paragraph(f"Deep search: {'Enabled' if deep_search else 'Disabled'}")
    writer.paragraph(f"Papers taken by Team 2 (selected for analysis): {team2_count}")
    results_elapsed = state.get("results_team_elapsed_sec")
    if results_elapsed is None and state.get("run_elapsed_sec") is not None:
        results_elapsed = state.get("run_elapsed_sec")
    writer.paragraph(
        f"Search timer: {format_elapsed_minutes_seconds(resolve_search_elapsed_sec(state))}"
    )
    writer.paragraph(
        f"Results team time: {format_elapsed_minutes_seconds(results_elapsed)}"
    )

    writer.blank(8)
    writer.subheading("Token usage by agent")
    writer.paragraph(
        "Source: API = gateway usage metadata; Est. (chars) = ~4 characters per token.",
        size=8,
    )
    writer.blank(4)

    table_rows: list[list[str]] = []
    for row in by_agent:
        if not isinstance(row, dict):
            continue
        team_label = str(row.get("team") or "")
        if team_label == "team1":
            team_label = "Team 1"
        elif team_label == "team2":
            team_label = "Team 2"
        table_rows.append(
            [
                str(row.get("agent_id") or "unknown"),
                team_label,
                _format_num(row.get("calls")),
                format_agent_token_source(row),
                _format_num(row.get("input_tokens")),
                _format_num(row.get("output_tokens")),
                _format_num(row.get("total_tokens")),
            ]
        )

    headers = ["Agent", "Team", "Calls", "Source", "Input", "Output", "Total"]
    col_fracs = [0.22, 0.09, 0.07, 0.18, 0.14, 0.14, 0.16]

    if table_rows:
        writer.table(
            headers,
            table_rows,
            col_fracs=col_fracs,
            footer_rows=[
                [
                    "Run total",
                    "",
                    _format_num(usage.get("calls")),
                    format_run_token_source(usage),
                    _format_num(usage.get("input_tokens")),
                    _format_num(usage.get("output_tokens")),
                    _format_num(usage.get("total_tokens")),
                ]
            ],
        )
    else:
        writer.paragraph("No per-agent token data was recorded for this run.", size=9)

    estimated = _coerce_int_safe(usage.get("estimated_calls"))
    if estimated > 0 and not table_rows:
        writer.blank(4)
        writer.paragraph(
            f"{estimated:,} LLM call(s) would use Est. (chars) when the gateway "
            "does not return usage metadata.",
            size=9,
        )
    elif not usage.get("total_tokens") and not by_agent:
        writer.blank(4)
        writer.paragraph(
            "Token counts stay at zero if the model gateway does not return "
            "usage metadata and estimation is disabled "
            "(set MAYA_TOKEN_ESTIMATE_WHEN_MISSING=1 to enable estimates).",
            size=9,
        )

    return writer.to_bytes()


def _coerce_int_safe(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0
