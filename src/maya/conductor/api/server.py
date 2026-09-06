"""
FastAPI server for the Maya Conductor API.

Run::

    uvicorn maya.conductor.api.server:app --reload --port 8002
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import Response as FastAPIResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from maya import config
from maya.conductor.api import sessions
from maya.conductor.api.mcp_probe import probe_mcp_search
from maya.conductor.api.rate_limit import rate_limit_middleware
from maya.conductor.api.readiness import get_readiness
from maya.conductor.api.request_log import (
    configure_maya_logging,
    request_log_middleware,
)
from maya.conductor.api.site_auth import (
    auth_status,
    clear_auth_cookie,
    create_session_token,
    set_auth_cookie,
    site_auth_middleware,
    site_auth_required,
    verify_access_code,
)
from maya.conductor.credential_context import temporary_credentials_context
from maya.conductor.llm_settings import (
    _persist_llm_settings,
    apply_llm_settings_to_env,
    load_llm_settings,
    prepare_llm_settings_for_save,
)
from maya.conductor.llm_settings import (
    settings_for_api as llm_settings_for_api,
)
from maya.conductor.llm_settings_probe import probe_llm_settings
from maya.conductor.mcp_providers import MCP_DATABASE_PROVIDERS
from maya.conductor.mcp_settings import (
    _persist_mcp_settings,
    apply_mcp_settings_to_env,
    ensure_semantic_scholar_from_env,
    load_mcp_settings,
    prepare_mcp_settings_for_save,
    settings_for_api,
)
from maya.conductor.mcp_settings_probe import probe_mcp_settings
from maya.conductor.research_settings import (
    research_settings_for_api,
    save_research_settings,
)

app = FastAPI(
    title="Maya Conductor API",
    description="Hub API: Team 1 research → Team 2 results → memory (G_confirm)",
    version="0.2.0",
)


@app.on_event("startup")
def _startup_apply_saved_settings() -> None:
    configure_maya_logging()
    if config.client_credentials_only():
        _wipe_shared_credential_files()
        apply_llm_settings_to_env(load_llm_settings())
        apply_mcp_settings_to_env(ensure_semantic_scholar_from_env(load_mcp_settings()))
        return
    apply_llm_settings_to_env(load_llm_settings())
    apply_mcp_settings_to_env(ensure_semantic_scholar_from_env(load_mcp_settings()))


def _wipe_shared_credential_files() -> None:
    """Remove leaked credentials/settings from shared server disk (public hosting)."""

    from maya.conductor.llm_settings import settings_path as llm_path
    from maya.conductor.mcp_settings import settings_path as mcp_path
    from maya.conductor.research_settings import settings_path as research_path

    for path in (llm_path(), mcp_path(), research_path()):
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5176",
        "http://127.0.0.1:5176",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.middleware("http")(site_auth_middleware)
app.middleware("http")(rate_limit_middleware)
app.middleware("http")(request_log_middleware)


class SiteLoginRequest(BaseModel):
    access_code: str = Field(..., min_length=1, description="Shared site access code")


class StartRequest(BaseModel):
    user_prompt: str = Field(..., min_length=3, description="Research question")
    thread_id: str | None = Field(
        default=None,
        description="Optional stable thread id for memory and checkpoints",
    )
    deep_search: bool = Field(
        default=False,
        description="When true, DS Collector gathers references from accepted papers after scoring",
    )
    client_llm: dict[str, Any] | None = Field(
        default=None,
        description="Browser-only LLM credentials (public hosting)",
    )
    client_mcp: dict[str, Any] | None = Field(
        default=None,
        description="Browser-only MCP/database credentials (public hosting)",
    )
    client_research: dict[str, Any] | None = Field(
        default=None,
        description="Browser-only research GUI settings (public hosting)",
    )


class ResearchSettingsUpdate(BaseModel):
    version: int | None = 1
    deep_search_refs_per_paper: int = Field(..., ge=1, le=20)
    max_results_per_searcher: int = Field(..., ge=1, le=100)
    grader_mode: str = Field(default="balanced", description="strict | balanced | open")
    strict_score_cutoff_pct: int = Field(
        default=35,
        ge=1,
        le=100,
        description="Min relevance score percent when grader_mode is strict",
    )


class McpProbeRequest(BaseModel):
    query: str = Field(..., min_length=2, description="Search query to send to MCP")
    limit: int | None = Field(default=5, ge=1, le=20)


class McpSettingsUpdate(BaseModel):
    version: int | None = 1
    unpaywall_email: str = ""
    providers: dict[str, dict[str, Any]] = Field(default_factory=dict)


class LlmSettingsUpdate(BaseModel):
    version: int | None = 1
    model: str = Field(..., min_length=1)
    base_url: str = ""
    api_key: str = ""


@app.get("/api/conductor/research-settings")
def api_get_research_settings() -> dict[str, Any]:
    """Deep search and other research GUI settings."""

    # Public mode: never expose shared-disk settings (visitor prefs are browser-only).
    if config.client_credentials_only():
        return research_settings_for_api({})
    return research_settings_for_api()


@app.put("/api/conductor/research-settings")
def api_put_research_settings(body: ResearchSettingsUpdate) -> dict[str, Any]:
    """Validate research GUI settings (persist only when not in public client mode)."""

    try:
        saved = save_research_settings(
            {
                "version": body.version or 1,
                "deep_search_refs_per_paper": body.deep_search_refs_per_paper,
                "max_results_per_searcher": body.max_results_per_searcher,
                "grader_mode": body.grader_mode,
                "strict_score_cutoff_pct": body.strict_score_cutoff_pct,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return research_settings_for_api(saved)


@app.get("/api/conductor/llm-settings")
def api_get_llm_settings() -> dict[str, Any]:
    """Current LLM configuration (API key masked)."""

    return llm_settings_for_api()


@app.put("/api/conductor/llm-settings")
def api_put_llm_settings(
    body: LlmSettingsUpdate,
    skip_connection_test: bool = False,
) -> dict[str, Any]:
    """Save LLM settings and apply to the running API process."""

    existing = {} if config.client_credentials_only() else load_llm_settings(create_default=False)
    try:
        prepared = prepare_llm_settings_for_save(
            {
                "version": body.version or 1,
                "model": body.model.strip(),
                "base_url": body.base_url.strip(),
                "api_key": body.api_key.strip(),
            },
            preserve_secrets_from=existing,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if config.client_credentials_only():
        with temporary_credentials_context(prepared, None):
            if skip_connection_test:
                response = llm_settings_for_api(prepared)
            else:
                connection_test = probe_llm_settings(prepared)
                if not connection_test.get("ok"):
                    raise HTTPException(
                        status_code=400,
                        detail=connection_test.get("message") or "LLM connection test failed",
                    ) from None
                response = llm_settings_for_api(prepared)
                response["connection_test"] = connection_test
        return response

    if skip_connection_test:
        saved = _persist_llm_settings(prepared)
        apply_llm_settings_to_env(saved)
        return llm_settings_for_api(saved)

    connection_test = probe_llm_settings(prepared)
    if not connection_test.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=connection_test.get("message") or "LLM connection test failed",
        ) from None

    saved = _persist_llm_settings(prepared)
    apply_llm_settings_to_env(saved)
    response = llm_settings_for_api(saved)
    response["connection_test"] = connection_test
    return response


@app.get("/api/conductor/mcp-providers")
def api_mcp_providers() -> dict[str, Any]:
    """Provider schema for the MCP settings UI."""

    return {"providers": MCP_DATABASE_PROVIDERS}


@app.get("/api/conductor/mcp-settings")
def api_get_mcp_settings() -> dict[str, Any]:
    """Current MCP database configuration (secrets masked)."""

    return settings_for_api()


def _probe_mcp_with_credentials(prepared: dict[str, Any]) -> dict[str, Any]:
    """Apply browser-only MCP credentials and run a bounded connection test."""

    with temporary_credentials_context(None, prepared):
        return probe_mcp_settings(prepared)


@app.put("/api/conductor/mcp-settings")
async def api_put_mcp_settings(
    body: McpSettingsUpdate,
    skip_connection_test: bool = False,
) -> dict[str, Any]:
    """Save MCP database settings and apply to the running API process."""

    existing = {} if config.client_credentials_only() else load_mcp_settings(create_default=False)
    try:
        prepared = prepare_mcp_settings_for_save(
            {
                "version": body.version or 1,
                "unpaywall_email": body.unpaywall_email.strip(),
                "providers": body.providers,
            },
            preserve_secrets_from=existing,
            require_unpaywall_email=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if config.client_credentials_only():
        if skip_connection_test:
            with temporary_credentials_context(None, prepared):
                response = settings_for_api(prepared)
            return response
        # Run the blocking probe off the event loop so a slow/rate-limited
        # provider (e.g. arXiv) never freezes the whole API.
        connection_test = await run_in_threadpool(_probe_mcp_with_credentials, prepared)
        if not connection_test.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=connection_test.get("message") or "MCP connection test failed",
            ) from None
        response = settings_for_api(prepared)
        response["connection_test"] = connection_test
        return response

    if skip_connection_test:
        saved = _persist_mcp_settings(prepared)
        apply_mcp_settings_to_env(saved)
        try:
            from maya.teams.research.mcp.client import reset_persistent_mcp_session

            await reset_persistent_mcp_session()
        except Exception:
            pass
        return settings_for_api(saved)

    connection_test = await run_in_threadpool(probe_mcp_settings, prepared)
    if not connection_test.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=connection_test.get("message") or "MCP connection test failed",
        ) from None

    saved = _persist_mcp_settings(prepared)
    apply_mcp_settings_to_env(saved)

    try:
        from maya.teams.research.mcp.client import reset_persistent_mcp_session

        await reset_persistent_mcp_session()
    except Exception:
        pass

    response = settings_for_api(saved)
    response["connection_test"] = connection_test
    return response


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "conductor", "version": "0.2.0"}


@app.get("/api/auth/status")
def api_auth_status(request: Request) -> dict[str, Any]:
    """Whether site auth is configured and whether this browser is signed in."""

    return auth_status(request)


@app.post("/api/auth/login")
def api_auth_login(body: SiteLoginRequest, request: Request) -> JSONResponse:
    if not site_auth_required():
        return JSONResponse(
            {
                "ok": True,
                "required": False,
                "authenticated": True,
                "detail": "Site auth is disabled",
            }
        )
    if not verify_access_code(body.access_code):
        raise HTTPException(status_code=401, detail="Invalid access code")
    token = create_session_token()
    response = JSONResponse({"ok": True, "required": True, "authenticated": True})
    set_auth_cookie(response, request, token)
    return response


@app.post("/api/auth/logout")
def api_auth_logout(request: Request) -> JSONResponse:
    response = JSONResponse(
        {
            "ok": True,
            "required": site_auth_required(),
            "authenticated": False,
        }
    )
    clear_auth_cookie(response, request)
    return response


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Avoid 404 noise in browser devtools when UI is served from the API."""

    return Response(status_code=204)


@app.post("/api/conductor/mcp-probe")
def api_mcp_probe(body: McpProbeRequest) -> dict[str, Any]:
    """Run one MCP search_papers call and return request/response diagnostics."""

    try:
        return probe_mcp_search(body.query, limit=body.limit)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/conductor/readiness")
def api_readiness() -> dict[str, Any]:
    """Pre-flight config check for the Conductor GUI."""

    return get_readiness()


@app.post("/api/conductor/start")
def api_start(body: StartRequest) -> dict[str, Any]:
    try:
        return sessions.start_conductor(
            body.user_prompt,
            thread_id=body.thread_id,
            deep_search_enabled=body.deep_search,
            client_llm=body.client_llm,
            client_mcp=body.client_mcp,
            client_research=body.client_research,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _owner_token_from_request(request: Request, body: dict[str, Any] | None = None) -> str | None:
    header = (request.headers.get("x-maya-owner-token") or "").strip()
    if header:
        return header
    query = (request.query_params.get("owner_token") or "").strip()
    if query:
        return query
    if body and isinstance(body.get("owner_token"), str):
        return body.get("owner_token") or None
    return None


def _http_from_session_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ValueError):
        msg = str(exc)
        status = 404 if "not found" in msg.lower() else 400
        return HTTPException(status_code=status, detail=msg)
    return HTTPException(status_code=500, detail=str(exc))


@app.post("/api/conductor/{session_id}/uploads")
async def api_upload_paper(
    request: Request,
    session_id: str,
    file: UploadFile = File(..., description="PDF file"),
    title: str = Form(""),
    doi: str = Form(""),
    url: str = Form(""),
) -> dict[str, Any]:
    """Upload a PDF at G3; paper is analyzed with selected Team 1 papers."""

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        if (file.content_type or "").lower() not in ("application/pdf", "application/x-pdf"):
            raise HTTPException(
                status_code=400,
                detail="Only PDF files are supported",
            )

    try:
        pdf_bytes = await file.read()
        return sessions.add_user_upload(
            session_id,
            pdf_bytes,
            title=title.strip(),
            doi=doi.strip() or None,
            url=url.strip() or None,
            owner_token=_owner_token_from_request(request),
        )
    except PermissionError as exc:
        raise _http_from_session_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/conductor/{session_id}/resume")
def api_resume(session_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
    try:
        owner = _owner_token_from_request(request, body)
        body = dict(body)
        body.pop("owner_token", None)
        return sessions.resume_conductor(session_id, body, owner_token=owner)
    except (PermissionError, ValueError) as exc:
        raise _http_from_session_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/conductor/memory/thread/{thread_id}")
def api_thread_memory_status(thread_id: str) -> dict[str, Any]:
    """Check whether a thread id already has saved memory records."""

    try:
        return sessions.get_thread_memory_status(thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/conductor/{session_id}/status")
def api_status(session_id: str, request: Request) -> dict[str, Any]:
    try:
        return sessions.get_status(
            session_id,
            owner_token=_owner_token_from_request(request),
        )
    except (PermissionError, ValueError) as exc:
        raise _http_from_session_error(exc) from exc


@app.get("/api/conductor/{session_id}/papers/{candidate_id}/pdf")
def api_paper_pdf(session_id: str, candidate_id: str, request: Request) -> FastAPIResponse:
    """Download the open-access PDF for an analyzed paper."""

    try:
        content, filename = sessions.get_paper_pdf(
            session_id,
            candidate_id,
            owner_token=_owner_token_from_request(request),
        )
    except PermissionError as exc:
        raise _http_from_session_error(exc) from exc
    except ValueError as exc:
        msg = str(exc)
        status = 404 if "not found" in msg.lower() or "Session not found" in msg else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return FastAPIResponse(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@app.get("/api/conductor/{session_id}/run-report.pdf")
def api_run_report_pdf(session_id: str, request: Request) -> FastAPIResponse:
    """Download summary, papers found, highlights, and draft as one PDF."""

    try:
        content, filename = sessions.get_run_report_pdf(
            session_id,
            owner_token=_owner_token_from_request(request),
        )
    except PermissionError as exc:
        raise _http_from_session_error(exc) from exc
    except ValueError as exc:
        msg = str(exc)
        status = 404 if "not found" in msg.lower() or "Session not found" in msg else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return FastAPIResponse(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@app.get("/api/conductor/{session_id}/token-usage.pdf")
def api_token_usage_pdf(session_id: str, request: Request) -> FastAPIResponse:
    """Download input prompt, run settings, and per-agent token usage as PDF."""

    try:
        content, filename = sessions.get_token_usage_pdf(
            session_id,
            owner_token=_owner_token_from_request(request),
        )
    except PermissionError as exc:
        raise _http_from_session_error(exc) from exc
    except ValueError as exc:
        msg = str(exc)
        status = 404 if "not found" in msg.lower() or "Session not found" in msg else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return FastAPIResponse(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


_GUI_ROOT = Path(__file__).resolve().parents[4]
_GUI_DIST = _GUI_ROOT / "gui-maya" / "dist"
if not _GUI_DIST.is_dir():
    _GUI_DIST = _GUI_ROOT / "gui-conductor" / "dist"
if _GUI_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_GUI_DIST), html=True), name="gui")
