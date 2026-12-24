"""
Research-team GUI settings (deep search limits, literature search mode).

In public/client-credentials mode, settings are never read from or written to
shared server disk. Callers must apply a per-job override from the browser.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from maya import config
from maya.safe_errors import PublicError

_SETTINGS_LOCK = threading.RLock()
_OVERRIDE = threading.local()
_DEFAULT_REFS_PER_PAPER = 2
_DEFAULT_GRADER_MODE = "balanced"
_DEFAULT_STRICT_SCORE_CUTOFF_PCT = 35
_DEFAULT_MAX_RESULTS_PER_SEARCHER = 10
_MAX_RESULTS_PER_SEARCHER_CAP = 100
_VALID_GRADER_MODES = frozenset({"strict", "balanced", "open"})

GraderModeSetting = Literal["strict", "balanced", "open"]


def _default_settings_path() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "research_settings.json"


def settings_path() -> Path:
    raw = (os.environ.get("MAYA_RESEARCH_SETTINGS_PATH") or "").strip()
    if raw:
        return Path(raw)
    return _default_settings_path()


def _ensure_parent() -> None:
    settings_path().parent.mkdir(parents=True, exist_ok=True)


def _env_max_results_per_searcher_default() -> int:
    raw = (os.environ.get("MAYA_MAX_RESULTS_PER_TASK") or "").strip()
    if not raw:
        return _DEFAULT_MAX_RESULTS_PER_SEARCHER
    try:
        n = int(raw)
    except ValueError:
        return _DEFAULT_MAX_RESULTS_PER_SEARCHER
    return max(1, min(_MAX_RESULTS_PER_SEARCHER_CAP, n))


def default_research_settings() -> dict[str, Any]:
    return {
        "version": 1,
        "deep_search_refs_per_paper": _DEFAULT_REFS_PER_PAPER,
        "max_results_per_searcher": _env_max_results_per_searcher_default(),
        "grader_mode": _DEFAULT_GRADER_MODE,
        "strict_score_cutoff_pct": _DEFAULT_STRICT_SCORE_CUTOFF_PCT,
    }


def _normalize_grader_mode(raw: Any) -> str:
    value = str(raw or _DEFAULT_GRADER_MODE).strip().lower()
    if value == "snowball_respect":
        return "balanced"
    if value == "mapping":
        return "open"
    if value in _VALID_GRADER_MODES:
        return value
    return _DEFAULT_GRADER_MODE


def normalize_research_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return default_research_settings()

    base = default_research_settings()
    try:
        n = int(
            raw.get("deep_search_refs_per_paper")
            if raw.get("deep_search_refs_per_paper") is not None
            else base["deep_search_refs_per_paper"]
        )
    except (TypeError, ValueError) as exc:
        raise PublicError("deep_search_refs_per_paper must be an integer") from exc

    if n < 1 or n > 20:
        raise PublicError("deep_search_refs_per_paper must be between 1 and 20")

    try:
        searcher_limit = int(
            raw.get("max_results_per_searcher")
            if raw.get("max_results_per_searcher") is not None
            else base["max_results_per_searcher"]
        )
    except (TypeError, ValueError) as exc:
        raise PublicError("max_results_per_searcher must be an integer") from exc

    if searcher_limit < 1 or searcher_limit > _MAX_RESULTS_PER_SEARCHER_CAP:
        raise PublicError(
            f"max_results_per_searcher must be between 1 and {_MAX_RESULTS_PER_SEARCHER_CAP}"
        )

    try:
        cutoff_pct = int(
            raw.get("strict_score_cutoff_pct")
            if raw.get("strict_score_cutoff_pct") is not None
            else base["strict_score_cutoff_pct"]
        )
    except (TypeError, ValueError) as exc:
        raise PublicError("strict_score_cutoff_pct must be an integer") from exc

    if cutoff_pct < 1 or cutoff_pct > 100:
        raise PublicError("strict_score_cutoff_pct must be between 1 and 100")

    return {
        "version": int(raw.get("version") or 1),
        "deep_search_refs_per_paper": n,
        "max_results_per_searcher": searcher_limit,
        "grader_mode": _normalize_grader_mode(raw.get("grader_mode")),
        "strict_score_cutoff_pct": cutoff_pct,
    }


@contextmanager
def research_settings_override(settings: dict[str, Any] | None) -> Iterator[None]:
    """Apply per-job research settings for the current thread only."""

    if not settings:
        yield
        return

    normalized = normalize_research_settings(settings)
    previous = getattr(_OVERRIDE, "settings", None)
    _OVERRIDE.settings = normalized
    try:
        yield
    finally:
        _OVERRIDE.settings = previous


def _active_research_settings() -> dict[str, Any]:
    override = getattr(_OVERRIDE, "settings", None)
    if isinstance(override, dict):
        return override
    try:
        from maya.conductor.run_credentials import get_active_research_settings

        active = get_active_research_settings()
        if isinstance(active, dict):
            return active
    except Exception:
        pass
    # Public mode: never fall back to shared disk (would leak across visitors).
    if config.client_credentials_only():
        return default_research_settings()
    return load_research_settings(create_default=False)


def load_research_settings(*, create_default: bool = True) -> dict[str, Any]:
    if config.client_credentials_only():
        return default_research_settings()

    path = settings_path()
    with _SETTINGS_LOCK:
        if not path.is_file():
            defaults = default_research_settings()
            if create_default:
                save_research_settings(defaults)
            return defaults
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_research_settings()
        return normalize_research_settings(raw)


def save_research_settings(settings: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_research_settings(settings)
    if config.client_credentials_only():
        # Validate only — persistence is browser-side in public mode.
        return normalized

    path = settings_path()
    with _SETTINGS_LOCK:
        _ensure_parent()
        path.write_text(
            json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return normalized


def get_deep_search_refs_per_paper() -> int:
    """How many reference papers to collect per accepted paper (default 2)."""

    return int(
        _active_research_settings().get("deep_search_refs_per_paper") or _DEFAULT_REFS_PER_PAPER
    )


def get_max_results_per_searcher() -> int:
    """Max papers each Team 1 Searcher requests from the literature database."""

    return int(
        _active_research_settings().get("max_results_per_searcher")
        or _env_max_results_per_searcher_default()
    )


def get_grader_mode() -> GraderModeSetting:
    """Literature search filtering mode from GUI settings."""

    mode = _normalize_grader_mode(_active_research_settings().get("grader_mode"))
    return mode  # type: ignore[return-value]


def get_strict_score_cutoff_fraction() -> float:
    """Minimum relevance score (0–1) when grader mode is strict."""

    pct = int(
        _active_research_settings().get("strict_score_cutoff_pct")
        or _DEFAULT_STRICT_SCORE_CUTOFF_PCT
    )
    return round(max(0.01, min(1.0, pct / 100.0)), 4)


def get_min_relevance_score_for_handoff() -> float:
    """
    Minimum Team 1 relevance score for G3 / handoff list.

    Strict mode uses the GUI cutoff; other modes use ``MAYA_MIN_RELEVANCE_SCORE``.
    """

    if get_grader_mode() == "strict":
        return get_strict_score_cutoff_fraction()

    raw = os.environ.get("MAYA_MIN_RELEVANCE_SCORE", "0.05").strip()
    try:
        return max(0.0, min(1.0, float(raw)))
    except ValueError:
        return 0.05


def research_settings_for_api(
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if settings is not None:
        data = normalize_research_settings(settings)
    elif config.client_credentials_only():
        data = default_research_settings()
    else:
        data = load_research_settings()
    return {
        "version": data["version"],
        "deep_search_refs_per_paper": data["deep_search_refs_per_paper"],
        "max_results_per_searcher": data["max_results_per_searcher"],
        "grader_mode": data["grader_mode"],
        "strict_score_cutoff_pct": data["strict_score_cutoff_pct"],
    }
