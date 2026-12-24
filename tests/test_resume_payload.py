"""Item 1: a browser can not inject URLs or file paths through resume."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from helpers import CLIENT_LLM, CLIENT_MCP, HEADERS, make_pdf, paper, plant_session

from maya.conductor.api import sessions


@pytest.fixture()
def resumed(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture what reaches the orchestrator instead of running it."""

    payloads: list[dict] = []

    def fake_resume(state, payload, *, deps=None):
        payloads.append(payload)
        return {**state, "phase": "team2"}

    monkeypatch.setattr(sessions, "resume_run", fake_resume)
    return payloads


def _wait(payloads: list[dict]) -> dict:
    deadline = time.monotonic() + 5
    while not payloads and time.monotonic() < deadline:
        time.sleep(0.01)
    return payloads[0]


@pytest.mark.parametrize("kind", ["g1", "g2", "g3", "g_confirm"])
def test_client_can_not_set_upload_fields(client, resumed, kind: str) -> None:
    plant_session(kind=kind)
    evil = paper("evil", source_db="user_upload", url="file:///etc/passwd#.pdf")
    response = client.post(
        "/api/conductor/sess1/resume",
        headers=HEADERS,
        json={
            "client_llm": CLIENT_LLM,
            "client_mcp": CLIENT_MCP,
            "confirmed": True,
            "selected_candidate_ids": ["evil"],
            "upload_scored_papers": [evil],
            "user_upload_pdf_paths": {"evil": "/etc/passwd"},
            "user_upload_fulltext": {"evil": {}},
            "anything_else": "file:///etc/passwd",
        },
    )
    assert response.status_code == 200
    payload = _wait(resumed)
    assert "passwd" not in str(payload)
    assert not {
        "upload_scored_papers",
        "user_upload_pdf_paths",
        "user_upload_fulltext",
        "anything_else",
    } & set(payload)


def test_server_still_attaches_real_uploads(client, resumed) -> None:
    session = plant_session()
    upload = client.post(
        "/api/conductor/sess1/uploads",
        headers=HEADERS,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "Mine", "url": "https://example.org/a"},
    )
    assert upload.status_code == 200, upload.text
    cid = upload.json()["candidate_id"]
    path = str(session.user_uploads[cid].pdf_path)
    response = client.post(
        "/api/conductor/sess1/resume",
        headers=HEADERS,
        json={
            "client_llm": CLIENT_LLM,
            "client_mcp": CLIENT_MCP,
            "confirmed": True,
            "selected_candidate_ids": [cid],
            "user_upload_pdf_paths": {cid: "/etc/passwd"},
        },
    )
    assert response.status_code == 200
    payload = _wait(resumed)
    assert payload["upload_scored_papers"][0]["candidate"]["title"] == "Mine"
    assert payload["user_upload_pdf_paths"] == {cid: path}


@pytest.mark.parametrize("scheme_url", ["file", "ftp"])
def test_pdf_download_never_reads_local_files(client, tmp_path: Path, scheme_url: str) -> None:
    """Even if a bad URL is stored, it is neither fetched nor described."""

    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")
    url = secret.as_uri().replace("file", scheme_url, 1) + "#.pdf"
    view = {"candidate_id": "evil", "title": "x", "url": url, "source_db": "openalex"}
    plant_session(kind=None, results_report={"status": "ok", "paper_views": [view]})
    response = client.get("/api/conductor/sess1/papers/evil/pdf", headers=HEADERS)
    assert response.status_code == 400
    for leak in ("TOP-SECRET", "secret.txt", "preview", "magic", "url=", "context", "sess1"):
        assert leak not in response.text


@pytest.mark.parametrize("url", ["http://127.0.0.1:1/a.pdf", "http://169.254.169.254/a.pdf"])
def test_pdf_download_refuses_internal_addresses(client, monkeypatch, url: str) -> None:
    import socket

    def no_connect(*_a, **_k):
        raise AssertionError("tried to connect to an internal address")

    view = {"candidate_id": "evil", "title": "x", "pdf_url": url, "source_db": "openalex"}
    plant_session(kind=None, results_report={"status": "ok", "paper_views": [view]})
    monkeypatch.setattr(socket, "create_connection", no_connect)
    response = client.get("/api/conductor/sess1/papers/evil/pdf", headers=HEADERS)
    assert response.status_code == 400
    assert "169.254" not in response.text and "127.0.0.1" not in response.text


def test_selected_ids_must_be_strings(client, resumed) -> None:
    plant_session()
    response = client.post(
        "/api/conductor/sess1/resume",
        headers=HEADERS,
        json={
            "client_llm": CLIENT_LLM,
            "client_mcp": CLIENT_MCP,
            "selected_candidate_ids": [{"a": 1}],
        },
    )
    assert response.status_code == 400
