"""
FastAPI server for the Maya research GUI.

Run::

    uvicorn maya.teams.research.api.server:app --reload --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from maya.conductor.api.errors import http_error
from maya.conductor.api.guards import AllowedHostMiddleware
from maya.conductor.api.startup_checks import require_private_dev_server
from maya.teams.research.api import sessions


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Development server without login or session ownership: this computer only.
    require_private_dev_server()
    yield


app = FastAPI(
    lifespan=_lifespan,
    title="Maya Research API",
    description="Backend for the beginner-friendly literature search GUI",
    version="0.1.0",
)

# React dev server (Vite) and common local ports.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(AllowedHostMiddleware)


class StartRequest(BaseModel):
    user_prompt: str = Field(..., min_length=3, description="Your research question")


class G1Request(BaseModel):
    selected_variant_ids: list[str] = Field(..., min_length=1)
    tags: list[dict[str, Any]]
    extraction_scheme: dict[str, Any]
    prompt_variants: list[dict[str, Any]] | None = None


class G2Request(BaseModel):
    relevance_form: dict[str, Any]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/research/start")
def api_start(body: StartRequest) -> dict[str, Any]:
    try:
        return sessions.start_research(body.user_prompt)
    except Exception as exc:
        raise http_error(exc) from exc


@app.post("/api/research/{session_id}/g1")
def api_g1(session_id: str, body: G1Request) -> dict[str, Any]:
    try:
        return sessions.submit_g1(session_id, body.model_dump())
    except Exception as exc:
        raise http_error(exc) from exc


@app.post("/api/research/{session_id}/g2")
def api_g2(session_id: str, body: G2Request) -> dict[str, Any]:
    try:
        return sessions.submit_g2(session_id, body.model_dump())
    except Exception as exc:
        raise http_error(exc) from exc


# Serve built React app in production (`gui/dist`).
_GUI_DIST = Path(__file__).resolve().parents[5] / "gui" / "dist"
if _GUI_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_GUI_DIST), html=True), name="gui")
