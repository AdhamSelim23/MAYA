"""
Per-call configuration overlay for the provider clients.

The clients normally read their configuration from ``os.environ`` (they run in
their own subprocess). When the API process calls them directly on behalf of one
visitor, it must not write that visitor's keys to the shared environment, so it
binds them here instead. The overlay lives in a ``ContextVar``: other threads and
requests never see it.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

# Never read from the server environment while an isolated overlay is active.
CREDENTIAL_NAMES = frozenset(
    {
        "UNPAYWALL_EMAIL",
        "SEMANTIC_SCHOLAR_API_KEY",
        "SEMANTIC_SCHOLAR_API_URL",
        "OPENALEX_API_KEY",
        "OPENALEX_API_URL",
        "OPENALEX_MAILTO",
        "ARXIV_API_URL",
        "MAYA_PAPERS_SEARCH_SOURCES",
        "MAYA_PAPERS_SETTINGS_PATH",
    }
)


@dataclass(frozen=True)
class _Overlay:
    values: Mapping[str, str] = field(default_factory=dict)
    isolated: bool = False
    settings: dict[str, Any] | None = None


_OVERLAY: ContextVar[_Overlay | None] = ContextVar("maya_papers_overlay", default=None)


def getenv(name: str, default: str | None = None) -> str | None:
    """``os.environ.get`` that honours the active overlay."""

    overlay = _OVERLAY.get()
    if overlay is not None:
        if name in overlay.values:
            return overlay.values[name]
        if overlay.isolated and name in CREDENTIAL_NAMES:
            return default
    return os.environ.get(name, default)


def overlay_settings() -> tuple[bool, dict[str, Any] | None]:
    """Return ``(isolated, settings)`` for the active overlay."""

    overlay = _OVERLAY.get()
    if overlay is None:
        return False, None
    return overlay.isolated, overlay.settings


@contextmanager
def override_env(
    values: Mapping[str, str],
    *,
    isolated: bool = False,
    settings: dict[str, Any] | None = None,
) -> Iterator[None]:
    """
    Bind configuration for the current thread/task only.

    ``isolated`` hides server credentials: a name missing from ``values`` reads as
    unset rather than falling back to ``os.environ`` or the settings file. Nested
    overlays add to the outer one and can not undo its isolation.
    """

    outer = _OVERLAY.get() or _Overlay()
    token = _OVERLAY.set(
        _Overlay(
            values={**outer.values, **values},
            isolated=isolated or outer.isolated,
            settings=settings if settings is not None else outer.settings,
        )
    )
    try:
        yield
    finally:
        _OVERLAY.reset(token)
