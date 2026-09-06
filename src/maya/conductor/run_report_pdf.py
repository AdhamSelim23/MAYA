"""
Build a PDF report for a completed Conductor run (summary, papers, highlights, draft).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from maya.conductor.schemas.types import ConductorState


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    # Helvetica built-in font is Latin-1; replace unsupported chars.
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _wrap_line(text: str, width: int = 92) -> list[str]:
    text = _safe_text(text).strip()
    if not text:
        return [""]
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        add = len(word) + (1 if current else 0)
        if current and length + add > width:
            lines.append(" ".join(current))
            current = [word]
            length = len(word)
        else:
            current.append(word)
            length += add
    if current:
        lines.append(" ".join(current))
    return lines or [""]


class _PdfWriter:
    """Minimal paginated text layout using PyMuPDF."""

    def __init__(self) -> None:
        try:
            import fitz  # pymupdf
        except ImportError as exc:  # pragma: no cover - optional gui extra
            raise RuntimeError(
                "Run report PDF export requires PyMuPDF (pip install pymupdf)"
            ) from exc

        self._fitz = fitz
        self.doc = fitz.open()
        self._page: Any = None
        self._y = 0.0
        self._margin = 54.0
        self._bottom = 0.0
        self._width = 0.0
        self.new_page()

    @property
    def page(self) -> Any:
        if self._page is None:
            self.new_page()
        return self._page

    def new_page(self) -> None:
        self._page = self.doc.new_page(width=595, height=842)  # A4
        self._width = self.page.rect.width - (2 * self._margin)
        self._bottom = self.page.rect.height - self._margin
        self._y = self._margin

    def _ensure_space(self, height: float) -> None:
        if self._y + height > self._bottom:
            self.new_page()

    def heading(self, text: str, *, size: float = 16) -> None:
        self._ensure_space(size + 10)
        self.page.insert_text(
            (self._margin, self._y + size),
            _safe_text(text),
            fontsize=size,
            fontname="helv",
        )
        self._y += size + 12

    def subheading(self, text: str, *, size: float = 13) -> None:
        self._ensure_space(size + 8)
        self.page.insert_text(
            (self._margin, self._y + size),
            _safe_text(text),
            fontsize=size,
            fontname="helv",
        )
        self._y += size + 8

    def paragraph(self, text: str, *, size: float = 10, indent: float = 0) -> None:
        for line in _wrap_line(text, width=92):
            self._ensure_space(size + 4)
            self.page.insert_text(
                (self._margin + indent, self._y + size),
                line,
                fontsize=size,
                fontname="helv",
            )
            self._y += size + 4
        self._y += 4

    def blank(self, height: float = 8) -> None:
        self._y += height

    def table(
        self,
        headers: list[str],
        rows: list[list[str]],
        *,
        col_fracs: list[float] | None = None,
        font_size: float = 9,
        header_fill: tuple[float, float, float] = (0.90, 0.90, 0.90),
        footer_rows: list[list[str]] | None = None,
    ) -> None:
        """Draw a bordered table with fixed column widths (fractions of content width)."""

        n_cols = len(headers)
        if n_cols == 0:
            return
        fracs = col_fracs or [1.0 / n_cols] * n_cols
        if len(fracs) != n_cols:
            fracs = [1.0 / n_cols] * n_cols
        total_frac = sum(fracs) or 1.0
        col_widths = [self._width * (f / total_frac) for f in fracs]
        row_h = font_size + 8
        pad = 4.0

        def _truncate(text: str, max_w: float) -> str:
            safe = _safe_text(text)
            if len(safe) <= 48:
                return safe
            approx = max(4, int(max_w / (font_size * 0.55)))
            return safe[:approx] + "…" if len(safe) > approx else safe

        def _draw_row(
            cells: list[str],
            *,
            fill: tuple[float, float, float] | None = None,
            bold: bool = False,
        ) -> None:
            self._ensure_space(row_h + 2)
            x0 = self._margin
            y0 = self._y
            row_rect = self._fitz.Rect(
                x0, y0, x0 + self._width, y0 + row_h
            )
            if fill:
                self.page.draw_rect(row_rect, color=fill, fill=fill)
            self.page.draw_rect(row_rect, color=(0.35, 0.35, 0.35), width=0.4)
            font = "hebo" if bold else "helv"
            x = x0
            for i, cell in enumerate(cells):
                w = col_widths[i] if i < len(col_widths) else col_widths[-1]
                if i > 0:
                    self.page.draw_line(
                        (x, y0),
                        (x, y0 + row_h),
                        color=(0.35, 0.35, 0.35),
                        width=0.4,
                    )
                label = _truncate(cell, w - 2 * pad)
                self.page.insert_text(
                    (x + pad, y0 + font_size + 2),
                    label,
                    fontsize=font_size,
                    fontname=font,
                )
                x += w
            self._y += row_h

        _draw_row(headers, fill=header_fill, bold=True)
        for row in rows:
            padded = list(row) + [""] * (n_cols - len(row))
            _draw_row(padded[:n_cols])
        if footer_rows:
            for row in footer_rows:
                padded = list(row) + [""] * (n_cols - len(row))
                _draw_row(padded[:n_cols], fill=(0.95, 0.95, 0.95), bold=True)
        self._y += 6

    def to_bytes(self) -> bytes:
        return self.doc.tobytes()


def _highlight_absence_reason(paper: dict[str, Any]) -> str | None:
    if (paper.get("highlights") or []):
        return None
    if paper.get("no_highlights_reason"):
        return str(paper["no_highlights_reason"])
    access = paper.get("fulltext_access") or ""
    detail = paper.get("error") or paper.get("fetch_error") or ""
    if access == "pdf_download_failed":
        return detail or "PDF could not be downloaded (no open-access PDF was found)."
    if access == "text_extraction_failed":
        return detail or "PDF was downloaded but text could not be extracted."
    if access == "abstract_only":
        return (
            detail
            or "Only the abstract was available; no highlight quotes matched the abstract text."
        )
    if paper.get("analysis_status") == "failed":
        return detail or "Full-text analysis failed for this paper."
    if detail:
        return str(detail)
    return "No highlight passages were recorded for this paper."


def _section_title_for(sections: list[dict[str, Any]], section_id: str) -> str | None:
    for sec in sections or []:
        if sec.get("section_id") == section_id:
            return str(sec.get("title") or section_id)
    return section_id or None


def build_run_report_pdf(state: ConductorState | dict[str, Any]) -> bytes:
    """Render run artifacts into a single PDF document."""

    writer = _PdfWriter()
    user_prompt = _safe_text(state.get("user_prompt") or "")
    thread_id = _safe_text(state.get("thread_id") or "")
    run_id = _safe_text(state.get("run_id") or "")
    run_summary = state.get("run_summary") or {}
    research = state.get("research_report") or {}
    results = state.get("results_report") or {}

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    writer.heading("MAYA Research Run Report")
    writer.paragraph(f"Generated: {generated}")
    if thread_id:
        writer.paragraph(f"Thread id: {thread_id}")
    if run_id:
        writer.paragraph(f"Run id: {run_id}")
    if user_prompt:
        writer.blank()
        writer.subheading("Research question")
        writer.paragraph(user_prompt)

    # --- Summary ---
    writer.blank(6)
    writer.heading("Summary", size=14)
    if run_summary:
        writer.paragraph(
            f"Memory saved: {'Yes' if run_summary.get('memory_stored') else 'No'}"
        )
        writer.paragraph(
            "Research status: "
            f"{run_summary.get('research_status', '—')} · "
            f"Results status: {run_summary.get('results_status', '—')} · "
            f"Ranked papers: {run_summary.get('ranked_count', '—')}"
        )
        if run_summary.get("notes"):
            writer.paragraph(_safe_text(run_summary["notes"]))
        top = run_summary.get("top_papers") or []
        if top:
            writer.subheading("Top papers")
            for i, paper in enumerate(top, start=1):
                writer.paragraph(
                    f"{i}. {_safe_text(paper.get('title') or 'Untitled')} "
                    f"(score {paper.get('relevance_score', '—')})"
                )
    else:
        writer.paragraph("No run summary was recorded.")

    if research:
        kept = len(research.get("papers") or [])
        writer.paragraph(
            f"Research team kept {kept} paper(s) after search and scoring."
        )

    # --- Papers found ---
    ranked = list(results.get("ranked_papers") or [])
    ranked.sort(key=lambda row: int(row.get("rank") or 0))

    writer.blank(6)
    writer.heading("Papers found", size=14)
    if results:
        writer.paragraph(f"Results status: {results.get('status', '—')}")
    if ranked:
        for row in ranked:
            writer.subheading(
                f"#{row.get('rank', '?')} {_safe_text(row.get('title') or 'Untitled')}"
            )
            if row.get("brief_descriptor"):
                writer.paragraph(_safe_text(row["brief_descriptor"]))
            writer.paragraph(
                f"Team 1 relevance: {row.get('team1_relevance_score', '—')} · "
                f"Results rank score: {row.get('results_rank_score', '—')} · "
                f"Highlights: {row.get('highlight_count', 0)}"
            )
            if row.get("rank_reason"):
                writer.paragraph(f"Rank reason: {_safe_text(row['rank_reason'])}")
            if row.get("highlight_count") in (0, None):
                reason = row.get("no_highlights_reason") or _highlight_absence_reason(row)
                if reason:
                    writer.paragraph(f"No highlights: {_safe_text(reason)}")
            writer.blank(4)
    else:
        writer.paragraph("No ranked papers in the results report.")

    # --- Highlights ---
    paper_views = results.get("paper_views") or []
    writer.blank(6)
    writer.heading("Highlights", size=14)
    if paper_views:
        seen: set[str] = set()
        for paper in paper_views:
            cid = paper.get("candidate_id") or ""
            if cid in seen:
                continue
            seen.add(cid)
            writer.subheading(_safe_text(paper.get("title") or cid or "Paper"))
            if paper.get("executive_summary"):
                writer.paragraph("Executive summary:")
                writer.paragraph(_safe_text(paper["executive_summary"]), indent=12)
            highlights = paper.get("highlights") or []
            if not highlights:
                reason = _highlight_absence_reason(paper)
                writer.paragraph(
                    f"No highlights: {_safe_text(reason) if reason else 'None recorded.'}"
                )
            else:
                for idx, hl in enumerate(highlights, start=1):
                    section = _section_title_for(
                        paper.get("sections") or [], hl.get("section_id") or ""
                    )
                    writer.paragraph(f"Highlight {idx}" + (f" ({section})" if section else ""))
                    quote = _safe_text(hl.get("quote") or "")
                    if quote:
                        for line in _wrap_line(f'"{quote}"', width=88):
                            writer.paragraph(line, indent=12)
                    if hl.get("what_it_is"):
                        writer.paragraph(
                            f"What it is: {_safe_text(hl['what_it_is'])}", indent=12
                        )
                    if hl.get("why_relevant"):
                        writer.paragraph(
                            f"Why relevant: {_safe_text(hl['why_relevant'])}", indent=12
                        )
                    writer.blank(2)
            writer.blank(4)
    else:
        writer.paragraph("No highlight views were stored for this run.")

    # --- Draft ---
    draft = _safe_text(results.get("draft_markdown") or "")
    writer.blank(6)
    writer.heading("Draft", size=14)
    if draft.strip():
        # Light markdown cleanup for plain-text PDF (keep content readable).
        plain = re.sub(r"^#+\s*", "", draft, flags=re.MULTILINE)
        plain = re.sub(r"\*\*(.+?)\*\*", r"\1", plain)
        plain = re.sub(r"`([^`]+)`", r"\1", plain)
        for block in plain.split("\n\n"):
            block = block.strip()
            if block:
                writer.paragraph(block)
                writer.blank(2)
    else:
        writer.paragraph("No draft markdown was generated for this run.")

    return writer.to_bytes()
