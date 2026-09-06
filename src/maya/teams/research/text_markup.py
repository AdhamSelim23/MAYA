"""Strip publisher XML/HTML markup from bibliographic text."""

from __future__ import annotations

import re

_TAG_RE = re.compile(r"<[^>]+>")


def strip_title_markup(text: str) -> str:
    """Remove inline tags such as ``<scp>AI</scp>`` from a title."""

    cleaned = _TAG_RE.sub("", text or "")
    return " ".join(cleaned.split())
