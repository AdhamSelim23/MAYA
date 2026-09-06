"""
Validate MCP provider API keys before save / env apply.
"""

from __future__ import annotations


def is_valid_openalex_api_key(key: str) -> bool:
    """Return True when ``key`` looks like a real OpenAlex key, not a curl example."""

    cleaned = (key or "").strip()
    if len(cleaned) < 8:
        return False
    if any(ch.isspace() for ch in cleaned):
        return False

    lowered = cleaned.lower()
    bad_markers = (
        "curl",
        "http://",
        "https://",
        "your_key",
        "api_key=",
        "api.openalex.org",
        '"',
        "'",
    )
    return not any(marker in lowered for marker in bad_markers)


def openalex_api_key_validation_error() -> str:
    return (
        "openalex.api_key looks invalid. Paste only the key string from OpenAlex "
        "(not a curl command, URL, or YOUR_KEY placeholder)."
    )
