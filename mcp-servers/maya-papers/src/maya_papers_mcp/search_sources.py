"""
Literature search for the active MCP database provider.
"""

from __future__ import annotations

from maya_papers_mcp.arxiv_client import search_arxiv
from maya_papers_mcp.openalex_client import search_openalex
from maya_papers_mcp.semantic_scholar_client import search_semantic_scholar
from maya_papers_mcp.settings import active_source_id


def search_enabled_sources(
    query: str,
    limit: int,
    *,
    arxiv_search_query: str | None = None,
) -> tuple[list[dict], list[str]]:
    """
    Search the single active provider.

    Returns (records, sources_used).
    """

    if limit < 1:
        return [], []

    source_id = active_source_id()
    batch: list[dict] = []

    if source_id == "arxiv":
        batch = search_arxiv(
            query,
            limit,
            arxiv_search_query=arxiv_search_query,
        )
    elif source_id == "semantic_scholar":
        batch = search_semantic_scholar(query, limit)
    elif source_id == "openalex":
        batch = search_openalex(query, limit)

    used = [source_id] if batch else []
    return batch[:limit], used
