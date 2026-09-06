"""
In-memory Conductor sessions for the HTTP API.

``session_id`` equals ``thread_id`` (one checkpoint namespace per user thread).

Start and resume run in background threads so the GUI can poll live ``progress``.
"""

from __future__ import annotations

import secrets
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from maya import config
from maya.conductor.api.user_upload_store import (
    StoredUserUpload,
    load_upload_pdf,
    save_upload,
)
from maya.conductor.credential_context import session_credentials_context
from maya.conductor.orchestrator import OrchestratorDeps, resume_run, start_run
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
from maya.teams.research.run import EXAMPLE_EXTRACTION_SCHEME
from maya.teams.research.schemas.types import PaperCandidate, ScoredPaper
from maya.teams.results.agents.draft_generator import build_incremental_results_report
from maya.teams.results.schemas.types import FullPaperDocument, PaperViewEntry, ResultsReport
from maya.teams.results.user_uploads import register_upload

_SESSIONS: dict[str, ConductorSession] = {}
# Final responses kept briefly so the GUI can poll after ``job_running=false``.
_COMPLETED: dict[str, dict[str, Any]] = {}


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
    from maya.conductor.llm_settings import prepare_llm_settings_for_save
    from maya.conductor.mcp_settings import prepare_mcp_settings_for_save

    llm = None
    mcp = None
    if client_llm:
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
        raise ValueError(
            "Language model settings are required — configure and save yours in Settings "
            "(stored only in your browser). Saving runs a connection test."
        )
    if not client_mcp or "@" not in str(client_mcp.get("unpaywall_email") or ""):
        raise ValueError(
            "Unpaywall email is required — add yours in Database settings "
            "(stored only in your browser)."
        )
    if deep_search_enabled and not _semantic_scholar_api_key_from_mcp(client_mcp):
        raise ValueError(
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

    sid = (thread_id or "").strip() or uuid.uuid4().hex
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
    _SESSIONS[sid] = session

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
    Register a user PDF during G3 (before resume).

    Returns ``scored_paper`` for the GUI list.
    """

    assert_session_owner(session_id, owner_token)
    session = _get_session(session_id)
    pending = session.state.get("pending_interrupt") or {}
    if pending.get("kind") != "g3":
        raise ValueError("PDF upload is only available at Team 2 paper selection (G3)")
    if session.job_running:
        raise ValueError("Wait until the run is paused at G3 before uploading")

    scored, document, raw = register_upload(pdf_bytes, title=title, doi=doi, url=url)
    cid = scored["candidate"]["candidate_id"]
    path = save_upload(session_id, cid, raw)
    stored = StoredUserUpload(
        candidate_id=cid,
        scored_paper=scored,
        document=document,
        pdf_path=path,
    )
    with session._lock:
        session.user_uploads[cid] = stored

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
    snapshot = dict(session.state)
    client_llm = payload.pop("client_llm", None)
    client_mcp = payload.pop("client_mcp", None)
    client_research = payload.pop("client_research", None)
    if isinstance(client_llm, dict) or isinstance(client_mcp, dict):
        prepared_llm, prepared_mcp = _prepare_client_credentials(
            client_llm if isinstance(client_llm, dict) else None,
            client_mcp if isinstance(client_mcp, dict) else None,
            preserve_llm_from=session.client_llm_settings,
            preserve_mcp_from=session.client_mcp_settings,
        )
        if prepared_llm is not None:
            session.client_llm_settings = prepared_llm
        if prepared_mcp is not None:
            session.client_mcp_settings = prepared_mcp
    if isinstance(client_research, dict):
        session.client_research_settings = _prepare_client_research(client_research)
    if config.client_credentials_only():
        _require_client_credentials(
            session.client_llm_settings,
            session.client_mcp_settings,
        )
    payload = _enrich_g3_resume_payload(session, payload)

    with session._lock:
        session.job_running = True
        session.job_error = None
        session.progress = _resume_progress(snapshot)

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


def get_paper_pdf(
    session_id: str,
    candidate_id: str,
    *,
    owner_token: str | None = None,
) -> tuple[bytes, str]:
    """
    Download PDF bytes for a paper in a completed (or done-phase) session.

    Returns ``(pdf_bytes, filename)``.
    """

    assert_session_owner(session_id, owner_token)
    uploaded = load_upload_pdf(session_id, candidate_id)
    if uploaded is not None:
        session = _SESSIONS.get(session_id)
        title = candidate_id
        if session is not None:
            with session._lock:
                stored = session.user_uploads.get(candidate_id)
            if stored is not None:
                title = stored.scored_paper["candidate"].get("title") or title
        filename = f"{safe_pdf_filename(title, candidate_id)}.pdf"
        return uploaded, filename

    report = _results_report_for_session(session_id)
    if report is None:
        raise ValueError("Session not found or run not finished")

    if report.get("status") == "skipped":
        raise ValueError("No analyzed papers in this run")

    view = _paper_view_entry(report, candidate_id)
    if view is None:
        raise ValueError(f"Paper not found: {candidate_id}")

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

    if stored_pdf_url:
        _add_candidate(stored_pdf_url, "paper_view")

    for pdf_url, source, _abstract in collect_pdf_url_candidates(
        doi=candidate.get("doi"),
        url=candidate.get("url"),
        title=candidate.get("title"),
    ):
        _add_candidate(pdf_url, source)

    if not candidates:
        raise ValueError("No PDF URL available for this paper")

    filename = f"{safe_pdf_filename(view.get('title') or '', candidate_id)}.pdf"
    base_context = {
        "session_id": session_id,
        "candidate_id": candidate_id,
        "title": (view.get("title") or "")[:120],
        "doi": view.get("doi") or "",
        "fulltext_access": view.get("fulltext_access") or "",
    }

    errors: list[str] = []
    pdf_bytes: bytes | None = None
    for pdf_url, source in candidates:
        try:
            pdf_bytes = fetch_pdf_bytes(
                pdf_url,
                context={
                    **base_context,
                    "pdf_resolve_source": source,
                },
            )
            break
        except ValueError as exc:
            errors.append(f"{source}: {exc}")
            continue

    if pdf_bytes is None:
        detail = "; ".join(errors[:4])
        if len(errors) > 4:
            detail += "; …"
        raise ValueError(
            f"PDF download failed from all configured sources ({len(errors)} attempts). {detail}"
        )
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
        raise ValueError("Session not found. Start a new run with POST /api/conductor/start.")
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
        raise ValueError("Run report is not available until results have been generated.")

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

    tid = (thread_id or "").strip()
    if not tid:
        raise ValueError("thread_id is required")
    if len(tid) > 128:
        raise ValueError("thread_id must be at most 128 characters")

    record_count = count_thread_memory_records(tid)
    return {
        "thread_id": tid,
        "record_count": record_count,
        "used_before": record_count > 0,
    }


def assert_session_owner(session_id: str, owner_token: str | None) -> None:
    """
    Ensure the caller owns this session (prevents session hijack / merge).

    Required whenever a session has an ``owner_token`` (always set on start).
    """

    expected: str | None = None
    session = _SESSIONS.get(session_id)
    if session is not None:
        expected = session.owner_token or None
    else:
        cached = _COMPLETED.get(session_id)
        if isinstance(cached, dict):
            expected = str(cached.get("owner_token") or "") or None

    if expected is None:
        # Unknown session — let the existing not-found path raise.
        return

    provided = (owner_token or "").strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise PermissionError(
            "This research session belongs to another browser tab. "
            "Start a new run from this device."
        )


def get_status(session_id: str, *, owner_token: str | None = None) -> dict[str, Any]:
    """Return current phase, plan, interrupts, progress, and partial reports."""

    assert_session_owner(session_id, owner_token)
    session = _SESSIONS.get(session_id)
    if session is not None:
        return _format_response(session, include_full_artifacts=True)
    cached = _COMPLETED.get(session_id)
    if cached is not None:
        out = {**cached, "job_running": False}
        out.pop("owner_token", None)
        return out
    raise ValueError("Session not found. Start a new run with POST /api/conductor/start.")


def _get_session(session_id: str) -> ConductorSession:
    session = _SESSIONS.get(session_id)
    if not session:
        raise ValueError("Session not found. Start a new run with POST /api/conductor/start.")
    return session


def _refresh_incremental_results(
    session: ConductorSession,
    tracker: ProgressTracker,
) -> None:
    """Publish partial ``results_report`` while Team 2 researchers finish."""

    if session.state.get("phase") != "team2":
        return
    research_report = session.state.get("research_report")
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
    session.state = {**session.state, "results_report": partial}


def _run_job(
    session: ConductorSession,
    fn: Callable[[Callable[[RunProgress], None], ProgressTracker], ConductorState],
) -> None:
    """Run orchestrator work on a daemon thread."""

    tracker = ProgressTracker()

    def on_progress(progress: RunProgress) -> None:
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
            with session._lock:
                session.state = state
                session.job_running = False
                if state.get("phase") == "failed":
                    session.job_error = state.get("error") or "Conductor run failed"
                else:
                    session.job_error = None
                # Drop ephemeral secrets between jobs; browser re-sends on resume.
                if config.client_credentials_only():
                    session.client_llm_settings = None
                    session.client_mcp_settings = None
                    session.client_research_settings = None
            sid = session.session_id
            if state.get("phase") == "done":
                completed = _format_response(session, include_full_artifacts=True)
                completed["owner_token"] = session.owner_token
                _COMPLETED[sid] = completed
                _SESSIONS.pop(sid, None)
        except Exception as exc:
            with session._lock:
                session.job_running = False
                session.job_error = str(exc)
                session.state = {
                    **session.state,
                    "phase": "failed",
                    "error": str(exc),
                    "pending_interrupt": None,
                }
                if config.client_credentials_only():
                    session.client_llm_settings = None
                    session.client_mcp_settings = None
                    session.client_research_settings = None

    threading.Thread(target=target, daemon=True).start()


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
        "session_id": state.get("thread_id") or session.session_id,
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

    _SESSIONS.clear()
    _COMPLETED.clear()
