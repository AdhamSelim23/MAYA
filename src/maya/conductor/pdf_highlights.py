"""
Apply Team 2 highlight quotes as yellow annotations on a PDF.
"""

from __future__ import annotations

import re
from typing import Any

_MIN_QUOTE_LEN = 12
_MAX_VARIANT_LEN = 200


def _quote_variants(quote: str) -> list[str]:
    """Search variants for text that may differ slightly in the PDF layer."""

    raw = (quote or "").strip()
    if not raw:
        return []

    variants: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        v = value.strip()
        if len(v) < _MIN_QUOTE_LEN or v in seen:
            return
        seen.add(v)
        variants.append(v)

    add(raw)
    collapsed = re.sub(r"\s+", " ", raw)
    add(collapsed)
    dehyphen = re.sub(r"-\s+", "", collapsed)
    add(dehyphen)

    if len(collapsed) > _MAX_VARIANT_LEN:
        add(collapsed[:_MAX_VARIANT_LEN])
        # Prefer a phrase boundary when truncating
        space = collapsed.rfind(" ", 0, _MAX_VARIANT_LEN)
        if space >= _MIN_QUOTE_LEN:
            add(collapsed[:space])

    return variants


def _unique_quotes(highlights: list[dict[str, Any]]) -> list[str]:
    quotes: list[str] = []
    seen: set[str] = set()
    for item in highlights:
        q = str(item.get("quote") or "").strip()
        if len(q) < _MIN_QUOTE_LEN:
            continue
        key = re.sub(r"\s+", " ", q).casefold()
        if key in seen:
            continue
        seen.add(key)
        quotes.append(q)
    return quotes


def apply_pdf_highlights(
    pdf_bytes: bytes,
    highlights: list[dict[str, Any]],
) -> bytes:
    """
    Return a copy of ``pdf_bytes`` with yellow highlight annotations for each quote.

    Uses PyMuPDF text search on the original PDF layout. Quotes that cannot be
    located are skipped (the rest of the PDF is still returned).
    """

    quotes = _unique_quotes(highlights)
    if not quotes:
        return pdf_bytes

    try:
        import fitz  # pymupdf
    except ImportError as exc:
        raise ValueError(
            "Highlighted PDF export requires PyMuPDF (pip install pymupdf)"
        ) from exc

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    marked: set[tuple[int, int, int, int, int]] = set()
    try:
        for quote in quotes:
            for variant in _quote_variants(quote):
                found_any = False
                for page in doc:
                    rects = page.search_for(variant)
                    if not rects:
                        continue
                    found_any = True
                    for rect in rects:
                        key = (
                            page.number,
                            int(rect.x0),
                            int(rect.y0),
                            int(rect.x1),
                            int(rect.y1),
                        )
                        if key in marked:
                            continue
                        marked.add(key)
                        annot = page.add_highlight_annot(rect)
                        annot.set_colors(stroke=(1, 1, 0))
                        annot.set_opacity(0.45)
                        annot.update()
                if found_any:
                    break
        return doc.tobytes(deflate=True)
    finally:
        doc.close()
