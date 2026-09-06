"""
Rank bibliography references for deep search by in-paper prominence.
"""

from __future__ import annotations

from typing import Any


def rank_references_for_deep_search(
    refs: list[dict[str, Any]],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    """
    Return up to ``limit`` references ranked by how prominently the parent paper cites them.

    Sort key (descending importance):
    1. ``in_paper_citation_count`` (Semantic Scholar context snippets)
    2. ``is_influential``
    3. bibliography order (``_bib_order``, ascending)
    """

    if limit < 1:
        return []

    ranked = sorted(
        refs,
        key=lambda r: (
            -int(r.get("in_paper_citation_count") or 0),
            -int(bool(r.get("is_influential"))),
            int(r.get("_bib_order") if r.get("_bib_order") is not None else 1_000_000),
        ),
    )

    result: list[dict[str, Any]] = []
    for ref in ranked[:limit]:
        cleaned = {k: v for k, v in ref.items() if k != "_bib_order"}
        result.append(cleaned)
    return result
