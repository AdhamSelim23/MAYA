"""
FastAPI server for the Maya Team 2 results GUI.

Run::

    uvicorn maya.teams.results.api.server:app --reload --port 8001
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from maya.teams.results.api import sessions

app = FastAPI(
    title="Maya Results API",
    description="Backend for Team 2 full-text analysis GUI",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:4174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartRequest(BaseModel):
    research_report: dict[str, Any] = Field(
        ...,
        description="Team 1 ResearchReport JSON",
    )


class G3Request(BaseModel):
    selected_candidate_ids: list[str] = Field(..., min_length=1)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "team": "results"}


@app.post("/api/results/start")
def api_start(body: StartRequest) -> dict[str, Any]:
    try:
        return sessions.start_results(body.research_report)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/results/{session_id}/g3")
def api_g3(session_id: str, body: G3Request) -> dict[str, Any]:
    try:
        return sessions.submit_g3(
            session_id,
            {"selected_candidate_ids": body.selected_candidate_ids},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


_GUI_DIST = Path(__file__).resolve().parents[5] / "gui-results" / "dist"
if _GUI_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_GUI_DIST), html=True), name="gui-results")
