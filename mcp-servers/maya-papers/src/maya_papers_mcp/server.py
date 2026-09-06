"""
MCP stdio server — tools: search_papers, get_paper_by_doi, get_paper_fulltext.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from maya_papers_mcp.arxiv_client import (
    fetch_arxiv_by_doi,
    fetch_arxiv_by_id,
)
from maya_papers_mcp.fulltext import fetch_fulltext
from maya_papers_mcp.search_sources import search_enabled_sources
from maya_papers_mcp.unpaywall_client import lookup_doi

logging.basicConfig(level=logging.INFO, stream=__import__("sys").stderr)
logger = logging.getLogger("maya_papers_mcp")

mcp = FastMCP("maya-papers")


def _paper_by_doi(doi: str) -> dict[str, Any]:
    """Unpaywall lookup with arXiv abstract enrichment."""

    try:
        uw = lookup_doi(doi)
        paper = dict(uw["paper"])
        if not (paper.get("abstract") or "").strip():
            hint = uw.get("arxiv_id_hint")
            if hint:
                meta = fetch_arxiv_by_id(hint)
                if meta and meta.get("abstract"):
                    paper["abstract"] = meta["abstract"]
            if not (paper.get("abstract") or "").strip():
                arxiv = fetch_arxiv_by_doi(doi)
                if arxiv and arxiv.get("abstract"):
                    paper["abstract"] = arxiv["abstract"]
                    if not paper.get("url"):
                        paper["url"] = arxiv.get("url")
        return paper
    except LookupError:
        arxiv = fetch_arxiv_by_doi(doi)
        if arxiv:
            return arxiv
        raise


@mcp.tool()
def search_papers(
    query: str,
    limit: int,
    tags: list[str] | None = None,
    arxiv_search_query: str | None = None,
) -> dict[str, Any]:
    """
    Search enabled literature databases for papers matching a keyword query.

    Args:
        query: Search string (natural language or arXiv id).
        limit: Maximum number of results (capped at 50).
        tags: Ignored in MVP (reserved for Maya compatibility).
        arxiv_search_query: Optional pre-built arXiv API query (distinct per Searcher).
    """

    _ = tags
    if not (query or "").strip():
        raise ValueError("query is required")
    if limit < 1:
        return {"results": []}

    # Guard against multi-paragraph queries from the Research Manager.
    q = " ".join(query.split())
    if len(q) > 400:
        q = q[:400].rsplit(" ", 1)[0]

    try:
        prebuilt = (arxiv_search_query or "").strip() or None
        results, sources_used = search_enabled_sources(
            q,
            int(limit),
            arxiv_search_query=prebuilt,
        )
        logger.info(
            "search_papers query=%r arxiv_sq=%r sources=%s returned %d",
            query,
            prebuilt or "(from query)",
            sources_used,
            len(results),
        )
        return {"results": results, "sources_used": sources_used}
    except Exception as exc:  # noqa: BLE001
        logger.exception("search_papers failed")
        raise ValueError(str(exc)) from exc


@mcp.tool()
def get_paper_by_doi(doi: str) -> dict[str, Any]:
    """Fetch one paper by DOI (Unpaywall + arXiv enrichment)."""

    if not (doi or "").strip():
        raise ValueError("doi is required")
    try:
        return _paper_by_doi(doi.strip())
    except LookupError as exc:
        raise ValueError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("get_paper_by_doi failed")
        raise ValueError(str(exc)) from exc


@mcp.tool()
def get_paper_fulltext(
    candidate_id: str,
    doi: str | None = None,
    url: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """
    Download open-access PDF and return sectioned full text.

    Resolution: Unpaywall (doi) → arXiv URL/id → configured databases (OpenAlex, S2, arXiv).
    """

    if not (candidate_id or "").strip():
        raise ValueError("candidate_id is required")
    try:
        return fetch_fulltext(
            candidate_id=candidate_id.strip(),
            doi=doi,
            url=url,
            title=title,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("get_paper_fulltext failed")
        raise ValueError(str(exc)) from exc


def main() -> None:
    """Run MCP server on stdio (for ``MAYA_MCP_COMMAND``)."""

    mcp.run()


if __name__ == "__main__":
    main()
