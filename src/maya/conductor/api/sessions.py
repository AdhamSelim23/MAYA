"""
In-memory Conductor sessions for the HTTP API.

``session_id`` equals ``thread_id`` (one checkpoint namespace per user thread).

Start and resume run in background threads so the GUI can poll live ``progress``.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from maya import config
from maya.conductor.api.errors import SessionOwnerError
from maya.conductor.api.user_upload_store import (
    StoredUserUpload,
    delete_session_uploads,
    save_upload,
    wipe_all_uploads,
)
from maya.conductor.credential_context import (
    papers_client_context,
    papers_settings_overlay,
    session_credentials_context,
)
from maya.conductor.orchestrator import OrchestratorDeps, release_run, resume_run, start_run
from maya.conductor.paper_pdf import fetch_pdf_bytes, safe_pdf_filename
from maya.conductor.pdf_highlights import apply_pdf_highlights
from maya.conductor.progress import ProgressTracker, iso_now
from maya.conductor.run_report_pdf import build_run_report_pdf
from maya.conductor.run_timing import (
    resolve_search_elapsed_sec,
    resolve_team2_elapsed_sec,
    update_search_timing,
)
from maya.conductor.schemas.types import ConductorState, RunProgress
from maya.conductor.token_usage_pdf import build_token_usage_pdf
from maya.conductor.validation import filter_client_resume_payload, validate_thread_id
from maya.safe_errors import (
    CapacityError,
    ConflictError,
    PublicError,
    SessionNotFoundError,
    log_exception,
    report,
)
from maya.teams.research.run import EXAMPLE_EXTRACTION_SCHEME
from maya.teams.research.schemas.types import PaperCandidate, ScoredPaper
from maya.teams.results.agents.draft_generator import build_incremental_results_report
from maya.teams.results.schemas.types import FullPaperDocument, PaperViewEntry, ResultsReport
from maya.teams.results.user_uploads import get_max_uploads_per_session, register_upload

_SESSIONS: dict[str, ConductorSession] = {}
# Final responses kept briefly so the GUI can poll after ``job_running=false``.
_COMPLETED: dict[str, dict[str, Any]] = {}
# Guards membership of the three registries. Never taken while holding a session lock.
_REGISTRY_LOCK = threading.RLock()
# Sessions whose worker thread is alive, including cancelled ones: a thread can not be
# killed, so it keeps its slot until it really stops.
_ACTIVE_JOBS: dict[int, str] = {}

_SWEEP_INTERVAL_SEC = 60.0
_sweeper_stop: threading.Event | None = None


class RunCancelledError(PublicError):
    """Raised inside a worker to stop a run whose session is gone."""


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    return max(1, int(raw)) if raw.isdigit() else default


def session_ttl_sec() -> float:
    """Idle time after which a session, its results and its uploads are dropped."""

    default = 120 if config.client_credentials_only() else 24 * 60
    return _env_int("MAYA_SESSION_TTL_MIN", default) * 60.0


def session_max_age_sec() -> float:
    """Upper bound on a session's life even while its page is polling."""

    return max(session_ttl_sec(), _env_int("MAYA_SESSION_MAX_AGE_HOURS", 24) * 3600.0)


def max_concurrent_runs() -> int:
    return _env_int("MAYA_MAX_CONCURRENT_RUNS", 4)


def max_open_sessions() -> int:
    """Paused, running and finished sessions kept in memory together."""

    return _env_int("MAYA_MAX_OPEN_SESSIONS", 50)


@dataclass
class ConductorSession:
    """Server-side handle for one Conductor run."""

    session_id: str
    state: ConductorState
    progress: RunProgress
    job_running: bool = False
    job_error: str | None = None
    user_uploads: dict[str, StoredUserUpload] = field(default_factory=dict)
    client_llm_settings: dict[str, Any] | None = None
    client_mcp_settings: dict[str, Any] | None = None
    client_research_settings: dict[str, Any] | None = None
    owner_token: str = ""
    created_at: float = field(default_factory=time.monotonic)
    last_seen: float = field(default_factory=time.monotonic)
    cancelled: bool = False
    uploads_in_progress: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)


def _placeholder_state(session_id: str, user_prompt: str) -> ConductorState:
    return {
        "phase": "planning",
        "thread_id": session_id,
        "run_id": "",
        "user_prompt": user_prompt,
        "pending_interrupt": None,
        "team1_checkpoint_id": f"{session_id}:team1",
        "team2_checkpoint_id": f"{session_id}:team2",
    }


def _initial_progress() -> RunProgress:
    tracker = ProgressTracker()
    tracker.set_conductor("starting", detail="Starting run…")
    return tracker.to_progress()


def _prepare_client_credentials(
    client_llm: dict[str, Any] | None,
    client_mcp: dict[str, Any] | None,
    *,
    preserve_llm_from: dict[str, Any] | None = None,
    preserve_mcp_from: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    from maya.conductor.llm_settings import load_llm_settings, prepare_llm_settings_for_save
    from maya.conductor.mcp_settings import prepare_mcp_settings_for_save

    llm = None
    mcp = None
    if client_llm:
        if preserve_llm_from is None and not config.client_credentials_only():
            # Compare with the saved endpoint, so its key can't go to another one.
            preserve_llm_from = load_llm_settings(create_default=False)
        llm = prepare_llm_settings_for_save(
            client_llm,
            preserve_secrets_from=preserve_llm_from,
        )
    if client_mcp:
        mcp = prepare_mcp_settings_for_save(
            client_mcp,
            preserve_secrets_from=preserve_mcp_from,
            require_unpaywall_email=config.client_credentials_only(),
        )
    return llm, mcp


def _prepare_client_research(
    client_research: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(client_research, dict):
        return None
    from maya.conductor.research_settings import normalize_research_settings

    return normalize_research_settings(client_research)


def _semantic_scholar_api_key_from_mcp(client_mcp: dict[str, Any] | None) -> str:
    if not client_mcp:
        return ""
    providers = client_mcp.get("providers")
    if not isinstance(providers, dict):
        return ""
    s2 = providers.get("semantic_scholar")
    if not isinstance(s2, dict):
        return ""
    return str(s2.get("api_key") or "").strip()


def _require_client_credentials(
    client_llm: dict[str, Any] | None,
    client_mcp: dict[str, Any] | None,
    *,
    deep_search_enabled: bool = False,
) -> None:
    if not config.client_credentials_only():
        return
    if not client_llm or not str(client_llm.get("model") or "").strip():
        raise PublicError(
            "Language model settings are required — configure and save yours in Settings "
            "(stored only in your browser). Saving runs a connection test."
        )
    if not client_llm.get("base_url") and not client_llm.get("api_key"):
        raise PublicError("An API key is required for the language model — add yours in Settings.")
    if not client_mcp or "@" not in str(client_mcp.get("unpaywall_email") or ""):
        raise PublicError(
            "Unpaywall email is required — add yours in Database settings "
            "(stored only in your browser)."
        )
    if deep_search_enabled and not _semantic_scholar_api_key_from_mcp(client_mcp):
        raise PublicError(
            "Deep search requires a Semantic Scholar API key — add yours in "
            "Database settings (stored only in your browser)."
        )


def start_conductor(
    user_prompt: str,
    *,
    thread_id: str | None = None,
    deep_search_enabled: bool = False,
    client_llm: dict[str, Any] | None = None,
    client_mcp: dict[str, Any] | None = None,
    client_research: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Start a Conductor run until the next human gate or completion.

    Returns immediately with ``job_running=true``; poll ``GET .../status``.
    """

    # A public visitor never picks the id: it is the key to the session, and to the
    # memory of the thread it names.
    requested = "" if config.client_credentials_only() else validate_thread_id(thread_id or "")
    sid = requested or uuid.uuid4().hex
    prepared_llm, prepared_mcp = _prepare_client_credentials(client_llm, client_mcp)
    prepared_research = _prepare_client_research(client_research)
    _require_client_credentials(
        prepared_llm,
        prepared_mcp,
        deep_search_enabled=deep_search_enabled,
    )
    owner_token = secrets.token_urlsafe(24)
    session = ConductorSession(
        session_id=sid,
        state=_placeholder_state(sid, user_prompt),
        progress=_initial_progress(),
        job_running=True,
        client_llm_settings=prepared_llm,
        client_mcp_settings=prepared_mcp,
        client_research_settings=prepared_research,
        owner_token=owner_token,
    )
    _register_session(session)

    def work(
        on_progress: Callable[[RunProgress], None],
        progress_tracker: ProgressTracker,
    ) -> ConductorState:
        deps = OrchestratorDeps(
            on_progress=on_progress,
            progress_tracker=progress_tracker,
        )
        return start_run(
            user_prompt, thread_id=sid, deep_search_enabled=deep_search_enabled, deps=deps
        )

    _run_job(session, work)
    response = _format_response(session)
    response["owner_token"] = owner_token
    return response


def _register_session(session: ConductorSession) -> None:
    """Add a new session and claim a run slot, or raise."""

    sweep_sessions()
    with _REGISTRY_LOCK:
        existing = _SESSIONS.get(session.session_id)
        if session.session_id in _ACTIVE_JOBS.values():
            # Also after a cancel: the old worker still shares this id's graphs.
            raise ConflictError(
                "A run with this thread id is still stopping or in progress. "
                "Try again in a moment, or use another id."
            )
        if existing is not None and existing.state.get("phase") != "failed":
            raise ConflictError(
                "A run with this thread id is still open. Finish or cancel it, or use another id."
            )
        if len(_SESSIONS) + len(_COMPLETED) >= max_open_sessions():
            raise CapacityError("The server is full right now. Please try again later.")
        _claim_run_slot(session)
        if existing is not None:
            _discard(existing)
        _forget_result(session.session_id)
        _SESSIONS[session.session_id] = session


def _claim_run_slot(session: ConductorSession) -> None:
    with _REGISTRY_LOCK:
        if id(session) in _ACTIVE_JOBS:
            raise ConflictError("This run is already in progress.")
        if len(_ACTIVE_JOBS) >= max_concurrent_runs():
            raise CapacityError("Too many runs are in progress. Please try again in a few minutes.")
        _ACTIVE_JOBS[id(session)] = session.session_id


def _release_run_slot(session: ConductorSession) -> None:
    with _REGISTRY_LOCK:
        _ACTIVE_JOBS.pop(id(session), None)


def _drop_uploads(session: ConductorSession) -> None:
    with session._lock:
        session.user_uploads.clear()
    delete_session_uploads(session.session_id)


def _forget_result(session_id: str) -> None:
    """Drop a finished run's results and any uploads kept with them."""

    with _REGISTRY_LOCK:
        cached = _COMPLETED.pop(session_id, None)
        if cached and cached.get("_uploads"):
            delete_session_uploads(session_id)


def _discard(session: ConductorSession) -> None:
    """Forget a session and everything it holds; a running worker stops itself."""

    with session._lock:
        session.cancelled = True
        session.client_llm_settings = None
        session.client_mcp_settings = None
        session.client_research_settings = None
    with _REGISTRY_LOCK:
        if _SESSIONS.get(session.session_id) is session:
            del _SESSIONS[session.session_id]
        running = id(session) in _ACTIVE_JOBS
    _drop_uploads(session)
    if not running:
        release_run(session.session_id)


def cancel_conductor(session_id: str, *, owner_token: str | None = None) -> None:
    """Stop a run and delete what it stored."""

    assert_session_owner(session_id, owner_token)
    session = _SESSIONS.get(session_id)
    if session is not None:
        _discard(session)
    _forget_result(session_id)


def sweep_sessions(now: float | None = None) -> None:
    """Drop sessions and results that are idle or too old."""

    current = time.monotonic() if now is None else now
    ttl, max_age = session_ttl_sec(), session_max_age_sec()
    with _REGISTRY_LOCK:
        expired = [
            session
            for session in _SESSIONS.values()
            if current - session.created_at > max_age
            or (id(session) not in _ACTIVE_JOBS and current - session.last_seen > ttl)
        ]
        for sid, cached in list(_COMPLETED.items()):
            if current - cached["_last_seen"] > ttl or current - cached["_finished_at"] > max_age:
                _forget_result(sid)
    for session in expired:
        _discard(session)


def start_background_cleanup() -> None:
    """Wipe leftovers of an earlier process and start the periodic sweep."""

    global _sweeper_stop
    stop_background_cleanup()
    wipe_all_uploads()
    stop = _sweeper_stop = threading.Event()

    def loop() -> None:
        while not stop.wait(_SWEEP_INTERVAL_SEC):
            try:
                sweep_sessions()
            except Exception as exc:
                log_exception("session sweep failed", exc)

    threading.Thread(target=loop, daemon=True, name="maya-session-sweeper").start()


def stop_background_cleanup() -> None:
    global _sweeper_stop
    if _sweeper_stop is not None:
        _sweeper_stop.set()
        _sweeper_stop = None


def _clear_stored_upload_document(stored: StoredUserUpload) -> None:
    """Drop extracted text from the in-memory session copy (PDF remains on disk)."""

    stored.document = {
        "candidate_id": stored.candidate_id,
        "title": stored.scored_paper["candidate"].get("title") or "",
        "source": "user_upload",
        "sections": [],
    }


def _enrich_g3_resume_payload(
    session: ConductorSession,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Attach user-upload scored papers and full text for G3 resume."""

    pending = session.state.get("pending_interrupt") or {}
    if pending.get("kind") != "g3":
        return payload

    selected = list(payload.get("selected_candidate_ids") or [])
    upload_scored: list[ScoredPaper] = []
    upload_fulltext: dict[str, FullPaperDocument] = {}
    with session._lock:
        for cid in selected:
            stored = session.user_uploads.get(cid)
            if stored is None:
                continue
            upload_scored.append(stored.scored_paper)
            upload_fulltext[cid] = stored.document

    if not upload_scored:
        return payload

    merged = dict(payload)
    merged["upload_scored_papers"] = upload_scored
    if config.alpha_sequential_fulltext():
        merged["user_upload_pdf_paths"] = {}
        with session._lock:
            for cid in selected:
                stored = session.user_uploads.get(cid)
                if stored is None:
                    continue
                merged["user_upload_pdf_paths"][cid] = str(stored.pdf_path)
                _clear_stored_upload_document(stored)
    else:
        merged["user_upload_fulltext"] = upload_fulltext
    return merged


def _require_upload_gate(session: ConductorSession) -> None:
    pending = session.state.get("pending_interrupt") or {}
    if session.cancelled:
        raise SessionNotFoundError()
    if pending.get("kind") != "g3":
        raise PublicError("PDF upload is only available at Team 2 paper selection (G3)")
    if session.job_running:
        raise PublicError("Wait until the run is paused at G3 before uploading")


@contextmanager
def upload_slot(session_id: str, *, owner_token: str | None = None) -> Iterator[None]:
    """
    Check that this caller may upload now and reserve one of the session's uploads.

    Entered before the request body is read, so nothing is buffered for a caller who
    could not store it anyway.
    """

    assert_session_owner(session_id, owner_token)
    session = _get_session(session_id)
    limit = get_max_uploads_per_session()
    with session._lock:
        _require_upload_gate(session)
        if len(session.user_uploads) + session.uploads_in_progress >= limit:
            raise PublicError(f"At most {limit} PDFs can be uploaded per run")
        session.uploads_in_progress += 1
    try:
        yield
    finally:
        with session._lock:
            session.uploads_in_progress -= 1


def add_user_upload(
    session_id: str,
    pdf_bytes: bytes,
    *,
    title: str = "",
    doi: str | None = None,
    url: str | None = None,
    owner_token: str | None = None,
) -> dict[str, Any]:
    """
    Register a user PDF during G3 (before resume). Call inside ``upload_slot``.

    Returns ``scored_paper`` for the GUI list.
    """

    assert_session_owner(session_id, owner_token)
    session = _get_session(session_id)
    with session._lock:
        _require_upload_gate(session)

    scored, document, raw = register_upload(pdf_bytes, title=title, doi=doi, url=url)
    cid = scored["candidate"]["candidate_id"]
    with session._lock:
        # The run may have been resumed or cancelled while the PDF was processed.
        _require_upload_gate(session)
        path = save_upload(session_id, cid, raw)
        session.user_uploads[cid] = StoredUserUpload(
            candidate_id=cid,
            scored_paper=scored,
            document=document,
            pdf_path=path,
        )

    return {"candidate_id": cid, "scored_paper": scored}


def list_user_uploads(session_id: str) -> list[ScoredPaper]:
    session = _get_session(session_id)
    with session._lock:
        return [u.scored_paper for u in session.user_uploads.values()]


def resume_conductor(
    session_id: str,
    payload: dict[str, Any],
    *,
    owner_token: str | None = None,
) -> dict[str, Any]:
    """Resume the current gate (G1, G2, G3, or G_confirm)."""

    assert_session_owner(session_id, owner_token)
    session = _get_session(session_id)
    payload = dict(payload)
    client_llm = payload.pop("client_llm", None)
    client_mcp = payload.pop("client_mcp", None)
    client_research = payload.pop("client_research", None)

    pending = session.state.get("pending_interrupt") or {}
    if session.job_running or not pending:
        raise ConflictError("This run is not waiting for input.")
    payload = filter_client_resume_payload(str(pending.get("kind") or ""), payload)

    prepared_llm, prepared_mcp = _prepare_client_credentials(
        client_llm if isinstance(client_llm, dict) else None,
        client_mcp if isinstance(client_mcp, dict) else None,
        preserve_llm_from=session.client_llm_settings,
        preserve_mcp_from=session.client_mcp_settings,
    )
    prepared_llm = prepared_llm or session.client_llm_settings
    prepared_mcp = prepared_mcp or session.client_mcp_settings
    _require_client_credentials(prepared_llm, prepared_mcp)
    prepared_research = _prepare_client_research(client_research)

    _claim_run_slot(session)
    try:
        with session._lock:
            if session.cancelled:
                raise SessionNotFoundError()
            snapshot = dict(session.state)
            if snapshot.get("pending_interrupt") != pending:
                raise ConflictError("This run is not waiting for input.")
            session.client_llm_settings = prepared_llm
            session.client_mcp_settings = prepared_mcp
            if prepared_research is not None:
                session.client_research_settings = prepared_research
            session.job_running = True
            session.job_error = None
            session.progress = _resume_progress(snapshot)
        payload = _enrich_g3_resume_payload(session, payload)
    except BaseException:
        _release_run_slot(session)
        raise

    def work(
        on_progress: Callable[[RunProgress], None],
        progress_tracker: ProgressTracker,
    ) -> ConductorState:
        deps = OrchestratorDeps(
            on_progress=on_progress,
            progress_tracker=progress_tracker,
        )
        return resume_run(snapshot, payload, deps=deps)

    _run_job(session, work)
    return _format_response(session)


def _resume_progress(state: ConductorState) -> RunProgress:
    pending = state.get("pending_interrupt") or {}
    kind = pending.get("kind", "")
    tracker = ProgressTracker()
    if kind in ("g1", "g2"):
        tracker.team = "team1"
        tracker.agent_label = "Team 1"
        tracker.detail = f"Resuming after {kind.upper()}…"
    elif kind == "g3":
        tracker.team = "team2"
        tracker.agent_label = "Team 2"
        tracker.detail = "Resuming after G3…"
    elif kind == "g_confirm":
        tracker.set_conductor("memory_store", detail="Applying your save choice…")
    else:
        tracker.set_conductor("starting", detail="Resuming run…")
    return tracker.to_progress()


def _results_report_for_session(session_id: str) -> ResultsReport | None:
    """Load finalized results for active or completed sessions."""

    session = _SESSIONS.get(session_id)
    if session is not None:
        with session._lock:
            report = session.state.get("results_report")
        return report if isinstance(report, dict) else None

    cached = _COMPLETED.get(session_id)
    if cached is not None:
        report = cached.get("results_report")
        return report if isinstance(report, dict) else None
    return None


def _paper_view_entry(
    report: ResultsReport,
    candidate_id: str,
) -> PaperViewEntry | None:
    for entry in report.get("paper_views") or []:
        if entry.get("candidate_id") == candidate_id:
            return entry
    return None


def _upload_files(session: ConductorSession) -> dict[str, tuple[str, Path]]:
    """Title and file of each uploaded PDF, by candidate id."""

    return {
        cid: (stored.scored_paper["candidate"].get("title") or cid, stored.pdf_path)
        for cid, stored in session.user_uploads.items()
    }


def get_paper_pdf(
    session_id: str,
    candidate_id: str,
    *,
    owner_token: str | None = None,
    client_mcp: dict[str, Any] | None = None,
) -> tuple[bytes, str]:
    """
    Download PDF bytes for a paper in a completed (or done-phase) session.

    ``client_mcp`` holds the visitor's own database settings in public mode, where
    the server does not keep them after a run. Returns ``(pdf_bytes, filename)``.
    """

    assert_session_owner(session_id, owner_token)
    session = _SESSIONS.get(session_id)
    if session is not None:
        with session._lock:
            uploads = _upload_files(session)
    else:
        uploads = (_COMPLETED.get(session_id) or {}).get("_uploads") or {}
    if candidate_id in uploads:
        title, path = uploads[candidate_id]
        if path.is_file():
            return path.read_bytes(), f"{safe_pdf_filename(title, candidate_id)}.pdf"

    results = _results_report_for_session(session_id)
    if results is None:
        raise PublicError("The results are not ready yet.")

    if results.get("status") == "skipped":
        raise PublicError("No analyzed papers in this run")

    view = _paper_view_entry(results, candidate_id)
    if view is None:
        raise PublicError("Paper not found in this run.")

    if view.get("source_db") == "user_upload":
        raise PublicError("This uploaded PDF was deleted from the server.")

    candidate: PaperCandidate = {
        "candidate_id": candidate_id,
        "title": view.get("title") or candidate_id,
        "abstract": "",
        "source_db": view.get("source_db") or "",
        "found_by_task_id": "",
    }
    if view.get("doi"):
        candidate["doi"] = view.get("doi")
    if view.get("url"):
        candidate["url"] = view.get("url")
    if view.get("raw_source_id"):
        candidate["raw_source_id"] = view.get("raw_source_id")

    from maya_papers_mcp.fulltext import collect_pdf_url_candidates

    stored_pdf_url = (view.get("pdf_url") or "").strip()
    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    def _add_candidate(url: str, source: str) -> None:
        key = url.strip().lower().rstrip("/")
        if not url or key in seen_urls:
            return
        seen_urls.add(key)
        candidates.append((url.strip(), source))

    # Links to OpenAlex's own copies are stored without the key they need; the lookup
    # below finds them again with it.
    if stored_pdf_url and "content.openalex.org" not in stored_pdf_url.lower():
        _add_candidate(stored_pdf_url, "paper_view")

    overlay = papers_settings_overlay(client_mcp) if client_mcp else papers_client_context()
    try:
        with overlay:
            found = collect_pdf_url_candidates(
                doi=candidate.get("doi"),
                url=candidate.get("url"),
                title=candidate.get("title"),
            )
    except Exception as exc:
        log_exception("PDF source lookup failed", exc)
        found = []
    for pdf_url, source, _abstract in found:
        _add_candidate(pdf_url, source)

    if not candidates:
        raise PublicError("No PDF URL available for this paper")

    filename = f"{safe_pdf_filename(view.get('title') or '', candidate_id)}.pdf"
    pdf_bytes: bytes | None = None
    for pdf_url, source in candidates:
        try:
            pdf_bytes = fetch_pdf_bytes(pdf_url, source=source)
            break
        except PublicError:
            continue  # already logged; try the next source

    if pdf_bytes is None:
        raise PublicError("The PDF could not be downloaded from any known source.")
    highlights = list(view.get("highlights") or [])
    if highlights:
        try:
            pdf_bytes = apply_pdf_highlights(pdf_bytes, highlights)
        except ValueError:
            # Return the unmarked PDF when highlight placement fails (e.g. quote drift).
            pass
    return pdf_bytes, filename


def _state_for_export(session_id: str) -> dict[str, Any]:
    """Load conductor state (active session or completed cache) for PDF export."""

    session = _SESSIONS.get(session_id)
    if session is not None:
        with session._lock:
            return dict(session.state)

    cached = _COMPLETED.get(session_id)
    if cached is None:
        raise SessionNotFoundError()
    return {
        "thread_id": cached.get("thread_id"),
        "run_id": cached.get("run_id"),
        "user_prompt": cached.get("user_prompt"),
        "deep_search_enabled": cached.get("deep_search_enabled"),
        "research_report": cached.get("research_report"),
        "results_report": cached.get("results_report"),
        "run_summary": cached.get("run_summary"),
        "token_usage": cached.get("token_usage"),
        "search_started_at": cached.get("search_started_at"),
        "search_elapsed_sec": cached.get("search_elapsed_sec"),
        "team2_started_at": cached.get("team2_started_at"),
        "results_team_elapsed_sec": cached.get("results_team_elapsed_sec"),
        "run_elapsed_sec": cached.get("run_elapsed_sec"),
    }


def get_run_report_pdf(
    session_id: str,
    *,
    owner_token: str | None = None,
) -> tuple[bytes, str]:
    """Build a PDF report for a finished (or cached) run."""

    assert_session_owner(session_id, owner_token)
    state = _state_for_export(session_id)
    results = state.get("results_report")
    if not results and not state.get("run_summary"):
        raise PublicError("Run report is not available until results have been generated.")

    pdf_bytes = build_run_report_pdf(state)
    short_id = (session_id or "run")[:12]
    filename = f"maya-run-report-{short_id}.pdf"
    return pdf_bytes, filename


def get_token_usage_pdf(
    session_id: str,
    *,
    owner_token: str | None = None,
) -> tuple[bytes, str]:
    """Build a PDF report for token usage on a finished (or cached) run."""

    assert_session_owner(session_id, owner_token)
    state = _state_for_export(session_id)
    pdf_bytes = build_token_usage_pdf(state)
    short_id = (session_id or "run")[:12]
    filename = f"maya-token-usage-{short_id}.pdf"
    return pdf_bytes, filename


def get_thread_memory_status(thread_id: str) -> dict[str, Any]:
    """Return whether ``thread_id`` already has stored memory records."""

    from maya.memory.retrieve import count_thread_memory_records

    tid = validate_thread_id(thread_id)
    if not tid:
        raise PublicError("thread_id is required")

    record_count = count_thread_memory_records(tid)
    return {
        "thread_id": tid,
        "record_count": record_count,
        "used_before": record_count > 0,
    }


def assert_session_owner(session_id: str, owner_token: str | None) -> None:
    """
    Ensure the caller owns this session; unknown sessions are refused.

    Also marks the session as in use, which postpones its expiry.
    """

    session = _SESSIONS.get(session_id)
    cached = _COMPLETED.get(session_id)
    if session is not None:
        expected = session.owner_token
    elif cached is not None:
        expected = str(cached.get("owner_token") or "")
    else:
        raise SessionNotFoundError()

    provided = (owner_token or "").strip()
    if (
        not expected
        or not provided
        or not secrets.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise SessionOwnerError()

    if session is not None:
        session.last_seen = time.monotonic()
    elif cached is not None:
        cached["_last_seen"] = time.monotonic()


def get_status(session_id: str, *, owner_token: str | None = None) -> dict[str, Any]:
    """Return current phase, plan, interrupts, progress, and partial reports."""

    assert_session_owner(session_id, owner_token)
    session = _SESSIONS.get(session_id)
    if session is not None:
        return _format_response(session, include_full_artifacts=True)
    cached = _COMPLETED.get(session_id)
    if cached is not None:
        hidden = {"owner_token", "_finished_at", "_last_seen", "_uploads"}
        out = {key: value for key, value in cached.items() if key not in hidden}
        out["job_running"] = False
        return out
    raise SessionNotFoundError()


def _get_session(session_id: str) -> ConductorSession:
    session = _SESSIONS.get(session_id)
    if not session:
        raise SessionNotFoundError()
    return session


def _refresh_incremental_results(
    session: ConductorSession,
    tracker: ProgressTracker,
) -> None:
    """
    Publish partial ``results_report`` while Team 2 researchers finish.

    Call without the session lock: every status request needs it, so holding it
    while the report is built would make the page think the server is gone.
    """

    with session._lock:
        state = session.state
    if state.get("phase") != "team2":
        return
    research_report = state.get("research_report")
    if not isinstance(research_report, dict):
        return

    analyses, failed_tasks = tracker.accumulated_team2()
    if not analyses:
        return

    partial = build_incremental_results_report(
        research_report=research_report,  # type: ignore[arg-type]
        paper_analyses=analyses,  # type: ignore[arg-type]
        failed_tasks=failed_tasks,  # type: ignore[arg-type]
        papers_selected=tracker.papers_selected_total or len(analyses),
    )
    with session._lock:
        session.state = {**session.state, "results_report": partial}


def _run_job(
    session: ConductorSession,
    fn: Callable[[Callable[[RunProgress], None], ProgressTracker], ConductorState],
) -> None:
    """Run orchestrator work on a daemon thread."""

    tracker = ProgressTracker()

    def on_progress(progress: RunProgress) -> None:
        if session.cancelled:
            raise RunCancelledError("This run was cancelled.")
        with session._lock:
            session.progress = progress
            session.state = update_search_timing(session.state, progress)
        _refresh_incremental_results(session, tracker)

    def target() -> None:
        try:
            with session_credentials_context(
                session.client_llm_settings,
                session.client_mcp_settings,
                session.client_research_settings,
            ) as _cred_id:
                state = fn(on_progress, tracker)
            failed = state.get("phase") == "failed"
            error = (state.get("error") or "Conductor run failed") if failed else None
        except Exception as exc:
            error = report("run failed", exc)
            state = {
                **session.state,
                "phase": "failed",
                "error": error,
                "pending_interrupt": None,
            }
        _finish_job(session, state, error)

    try:
        threading.Thread(target=target, daemon=True).start()
    except RuntimeError:
        _release_run_slot(session)
        raise


def _finish_job(session: ConductorSession, state: ConductorState, error: str | None) -> None:
    """Record how a job ended and free what it no longer needs."""

    sid = session.session_id
    phase = state.get("phase")
    # On the user's own computer uploads stay available for as long as the results.
    keep_uploads = phase == "done" and not config.client_credentials_only()
    kept: dict[str, tuple[str, Path]] = {}
    try:
        if keep_uploads and not session.cancelled:
            with session._lock:
                kept = _upload_files(session)
            release_run(sid)
        elif phase in ("done", "failed") or session.cancelled:
            _drop_uploads(session)
            release_run(sid)
        with session._lock:
            session.state = state
            session.job_error = error
            session.last_seen = time.monotonic()
            # Drop ephemeral secrets between jobs; browser re-sends on resume.
            if config.client_credentials_only():
                session.client_llm_settings = None
                session.client_mcp_settings = None
                session.client_research_settings = None
        if phase == "done":
            completed = _format_response(session, include_full_artifacts=True)
            now = time.monotonic()
            completed.update(
                owner_token=session.owner_token,
                job_running=False,
                uploads_available=bool(kept),
                _uploads=kept,
                _finished_at=now,
                _last_seen=now,
            )
            with _REGISTRY_LOCK:
                if not session.cancelled:
                    _COMPLETED[sid] = completed
                    _SESSIONS.pop(sid, None)
    finally:
        # Last, so a client that sees the job stopped can resume at once.
        _release_run_slot(session)
        with session._lock:
            session.job_running = False


def _step_label(state: ConductorState) -> str:
    pending = state.get("pending_interrupt")
    if pending:
        return str(pending.get("kind", "interrupt"))
    phase = state.get("phase")
    if phase in ("done", "failed"):
        return phase
    return str(phase or "unknown")


def _format_response(
    session: ConductorSession,
    *,
    include_full_artifacts: bool = False,
) -> dict[str, Any]:
    """Map session state to API JSON."""

    with session._lock:
        state = session.state
        progress = dict(session.progress)
        job_running = session.job_running
        job_error = session.job_error

    step = _step_label(state)
    pending = state.get("pending_interrupt")

    out: dict[str, Any] = {
        "session_id": session.session_id,
        "thread_id": state.get("thread_id") or session.session_id,
        "run_id": state.get("run_id"),
        "phase": state.get("phase"),
        "step": step,
        "user_prompt": state.get("user_prompt"),
        "deep_search_enabled": bool(state.get("deep_search_enabled")),
        "macro_plan": state.get("macro_plan"),
        "memory_context": state.get("memory_context"),
        "team1_checkpoint_id": state.get("team1_checkpoint_id"),
        "team2_checkpoint_id": state.get("team2_checkpoint_id"),
        "job_running": job_running,
        "progress": progress,
        "last_progress_at": progress.get("updated_at") or iso_now(),
    }

    if job_error:
        out["job_error"] = job_error

    if pending:
        out["pending_interrupt"] = pending
        kind = pending.get("kind")
        payload = pending.get("payload") or {}
        if kind == "g1":
            out["g1"] = payload
            out["example_extraction_scheme"] = EXAMPLE_EXTRACTION_SCHEME
        elif kind == "g2":
            out["g2"] = payload
        elif kind == "g3":
            out["g3"] = payload
            offered = payload.get("papers_offered") or []
            out["papers_offered_count"] = len(offered)
            with session._lock:
                out["user_uploads"] = [u.scored_paper for u in session.user_uploads.values()]
        elif kind == "g_confirm":
            out["g_confirm"] = payload
            out["memory_preview"] = state.get("memory_preview") or payload

    if state.get("memory_preview") and step == "g_confirm":
        out["memory_preview"] = state["memory_preview"]

    if state.get("research_report") is not None:
        out["research_report"] = state["research_report"]

    diag = list(progress.get("search_diagnostics") or [])
    report = state.get("research_report") or {}
    if isinstance(report, dict) and report.get("search_diagnostics"):
        diag = list(report["search_diagnostics"])
    if diag:
        out["search_diagnostics"] = diag

    if (
        include_full_artifacts
        or step == "done"
        or (job_running and state.get("results_report") is not None)
    ):
        if state.get("results_report") is not None:
            out["results_report"] = state["results_report"]
        if state.get("run_summary") is not None:
            out["run_summary"] = state["run_summary"]

    if state.get("error"):
        out["error"] = state["error"]

    if state.get("token_usage"):
        out["token_usage"] = state["token_usage"]

    if state.get("search_started_at") is not None:
        out["search_started_at"] = state["search_started_at"]
        out["search_timer_running"] = state.get("search_elapsed_sec") is None
    search_elapsed = resolve_search_elapsed_sec(state)
    if search_elapsed is not None:
        out["search_elapsed_sec"] = search_elapsed

    if state.get("team2_started_at") is not None:
        out["team2_started_at"] = state["team2_started_at"]
    if state.get("results_team_elapsed_sec") is not None:
        out["results_team_elapsed_sec"] = state["results_team_elapsed_sec"]
        out["results_team_timer_running"] = False
    elif state.get("team2_started_at") is not None and state.get("phase") == "team2":
        out["results_team_timer_running"] = True
    if state.get("run_elapsed_sec") is not None:
        out["run_elapsed_sec"] = state["run_elapsed_sec"]
    elapsed = resolve_team2_elapsed_sec(state)
    if elapsed is not None:
        out["team2_elapsed_sec"] = elapsed

    if not progress.get("updated_at"):
        progress["updated_at"] = iso_now()
        out["progress"] = progress

    return out


def clear_sessions_for_tests() -> None:
    """Reset in-memory sessions (tests only)."""

    with _REGISTRY_LOCK:
        _SESSIONS.clear()
        _COMPLETED.clear()
        _ACTIVE_JOBS.clear()
