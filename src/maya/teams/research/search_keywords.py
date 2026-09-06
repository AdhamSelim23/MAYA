"""Keyword extraction for MCP search queries (delegates to maya-papers when installed)."""

from __future__ import annotations

import re

try:
    from maya_papers_mcp.query_keywords import extract_search_keywords
except ImportError:

    def extract_search_keywords(text: str, *, max_terms: int = 8) -> list[str]:
        """Minimal fallback when maya-papers is not on PYTHONPATH."""

        stop = {"the", "and", "for", "on", "in", "of", "to", "focuses", "studies"}
        out: list[str] = []
        seen: set[str] = set()
        for t in re.findall(r"[\w@][\w@.\-]*", text or ""):
            if t.lower() in stop or t.lower() in seen:
                continue
            if len(t) < 3:
                continue
            seen.add(t.lower())
            out.append(t)
            if len(out) >= max_terms:
                break
        return out
