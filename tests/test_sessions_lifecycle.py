"""Items 6-9: session ids, ownership, uploads, cleanup and capacity."""

from __future__ import annotations

import io
import threading
import time

import pytest
from helpers import CLIENT_LLM, CLIENT_MCP, HEADERS, OWNER, make_pdf, plant_session

from maya.conductor.api import sessions, user_upload_store


@pytest.fixture()
def held_runs(monkeypatch: pytest.MonkeyPatch):
    """Runs that stay in progress until the test releases them."""

    release = threading.Event()

    def fake_start(prompt, thread_id=None, *, deep_search_enabled=False, deps=None):
        release.wait(5)
        return {**sessions._placeholder_state(thread_id, prompt), "phase": "failed", "error": "x"}

    monkeypatch.setattr(sessions, "start_run", fake_start)
    yield release
    release.set()


def _start(client, **extra):
    body = {"user_prompt": "a question", "client_llm": CLIENT_LLM, "client_mcp": CLIENT_MCP}
    return client.post("/api/conductor/start", json={**body, **extra})


def _upload(client, sid="sess1", data: bytes | None = None, headers=HEADERS, name="a.pdf", **form):
    return client.post(
        f"/api/conductor/{sid}/uploads",
        headers=headers,
        files={"file": (name, make_pdf() if data is None else data, "application/pdf")},
        data=form,
    )


def _wait_for(check) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


# --- item 6 -------------------------------------------------------------------


def test_public_start_ignores_the_client_thread_id(client, held_runs) -> None:
    victim = plant_session("victim")
    response = _start(client, thread_id="victim")
    assert response.status_code == 200
    assert response.json()["session_id"] != "victim"
    assert sessions._SESSIONS["victim"] is victim


def test_local_start_rejects_an_id_in_use(client, held_runs, monkeypatch) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    victim = plant_session("mine")
    assert _start(client, thread_id="mine").status_code == 409
    assert sessions._SESSIONS["mine"] is victim
    assert _start(client, thread_id="a/b").status_code == 400
    assert _start(client, thread_id="fresh").json()["session_id"] == "fresh"


# --- item 7 -------------------------------------------------------------------


def test_unknown_session_is_denied_even_if_files_remain(client) -> None:
    cid = "upload_0123456789ab"
    user_upload_store.save_upload("gone", cid, make_pdf())
    legacy = user_upload_store._UPLOAD_ROOT / "gone"
    legacy.mkdir(parents=True)
    (legacy / f"{cid}.pdf").write_bytes(make_pdf())
    for headers in ({}, HEADERS):
        response = client.get(f"/api/conductor/gone/papers/{cid}/pdf", headers=headers)
        assert response.status_code == 404


def test_owner_token_in_query_string_is_ignored(client) -> None:
    plant_session()
    url = "/api/conductor/sess1/status"
    assert client.get(f"{url}?owner_token={OWNER}").status_code == 403
    assert client.get(url, headers=HEADERS).status_code == 200
    body = {"confirmed": True, "owner_token": OWNER}
    assert client.post("/api/conductor/sess1/resume", json=body).status_code == 403


def test_completed_session_needs_the_owner_and_hides_the_token(client) -> None:
    now = time.monotonic()
    sessions._COMPLETED["done1"] = {
        "phase": "done", "owner_token": OWNER, "_finished_at": now, "_last_seen": now,
    }  # fmt: skip
    assert client.get("/api/conductor/done1/status").status_code == 403
    response = client.get("/api/conductor/done1/status", headers=HEADERS)
    assert response.status_code == 200
    assert OWNER not in response.text and "_last_seen" not in response.text


# --- item 8 -------------------------------------------------------------------


def test_upload_checks_owner_and_gate_before_reading(client) -> None:
    plant_session("other", kind="g2")

    boundary = {"content-type": "multipart/form-data; boundary=x"}
    for sid, headers, expected in (
        ("missing", HEADERS, 404),
        ("other", {}, 403),
        ("other", HEADERS, 400),
    ):
        response = client.post(
            f"/api/conductor/{sid}/uploads", headers={**headers, **boundary}, content=b"--x--"
        )
        assert response.status_code == expected, (sid, response.text)


def test_upload_size_is_enforced_while_streaming(client, monkeypatch) -> None:
    monkeypatch.setenv("MAYA_MAX_UPLOAD_PDF_MB", "1")
    plant_session()
    sent = 0

    def chunks():
        nonlocal sent
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n%PDF'
        for _ in range(64):
            sent += 1
            yield b"0" * 1_000_000
        yield b"\r\n--x--\r\n"

    response = client.post(
        "/api/conductor/sess1/uploads",
        headers={**HEADERS, "content-type": "multipart/form-data; boundary=x"},
        content=chunks(),
    )
    assert response.status_code == 413
    # Between the PDF limit and the form allowance: checked again after parsing.
    assert _upload(client, data=b"%PDF" + b"0" * 1_200_000).status_code == 413
    assert sessions._SESSIONS["sess1"].uploads_in_progress == 0


def test_json_bodies_are_capped(client) -> None:
    response = client.post("/api/conductor/start", content=io.BytesIO(b"x" * 3_000_000).read())
    assert response.status_code == 413


@pytest.mark.parametrize("data", [b"MZ not a pdf", b"<html></html>", b"  %PDF-1.4", b"%PDF-junk"])
def test_upload_requires_a_real_pdf(client, data: bytes) -> None:
    plant_session()
    assert _upload(client, data=data).status_code == 400


def test_upload_page_text_and_count_limits(client, monkeypatch) -> None:
    plant_session()
    monkeypatch.setenv("MAYA_MAX_UPLOAD_PDF_PAGES", "2")
    assert "pages" in _upload(client, data=make_pdf(pages=3)).json()["detail"]
    monkeypatch.setenv("MAYA_MAX_UPLOAD_TEXT_CHARS", "10")
    assert "characters" in _upload(client).json()["detail"]
    monkeypatch.delenv("MAYA_MAX_UPLOAD_TEXT_CHARS")
    monkeypatch.setenv("MAYA_MAX_UPLOADS_PER_SESSION", "1")
    assert _upload(client).status_code == 200
    assert "At most 1" in _upload(client).json()["detail"]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)", "//evil"])
def test_upload_link_must_be_http(client, url: str) -> None:
    plant_session()
    assert _upload(client, url=url).status_code == 400


def test_uploaded_pdf_can_be_downloaded_by_its_owner_with_any_title(client) -> None:
    plant_session()
    cid = _upload(client, title='Über 研究 "x"').json()["candidate_id"]
    path = f"/api/conductor/sess1/papers/{cid}/pdf"
    response = client.get(path, headers=HEADERS)
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")
    assert client.get(path).status_code == 403


# --- item 9 -------------------------------------------------------------------


def _files() -> list:
    root = user_upload_store._UPLOAD_ROOT
    return [p for p in root.rglob("*") if p.is_file()] if root.is_dir() else []


@pytest.mark.parametrize("phase", ["done", "failed"])
def test_uploads_are_deleted_when_the_run_ends(client, monkeypatch, phase: str) -> None:
    plant_session()
    cid = _upload(client).json()["candidate_id"]
    assert _files()
    monkeypatch.setattr(
        sessions,
        "resume_run",
        lambda state, payload, deps=None: {**state, "phase": phase, "pending_interrupt": None},
    )
    body = {"client_llm": CLIENT_LLM, "client_mcp": CLIENT_MCP, "selected_candidate_ids": [cid]}
    response = client.post("/api/conductor/sess1/resume", headers=HEADERS, json=body)
    assert response.status_code == 200
    _wait_for(lambda: not sessions._ACTIVE_JOBS)
    assert _files() == []


def _finish_local_run(client, monkeypatch) -> str:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    plant_session()
    cid = _upload(client).json()["candidate_id"]
    monkeypatch.setattr(
        sessions,
        "resume_run",
        lambda state, payload, deps=None: {**state, "phase": "done", "pending_interrupt": None},
    )
    body = {"selected_candidate_ids": [cid]}
    assert client.post("/api/conductor/sess1/resume", headers=HEADERS, json=body).status_code == 200
    _wait_for(lambda: not sessions._ACTIVE_JOBS)
    return cid


def test_local_uploads_stay_downloadable_until_the_results_expire(client, monkeypatch) -> None:
    cid = _finish_local_run(client, monkeypatch)
    status = client.get("/api/conductor/sess1/status", headers=HEADERS)
    assert status.json()["uploads_available"] is True
    assert "_uploads" not in status.text and "user_uploads" not in status.text
    path = f"/api/conductor/sess1/papers/{cid}/pdf"
    assert client.get(path).status_code == 403
    response = client.get(path, headers=HEADERS)
    assert response.status_code == 200 and response.content.startswith(b"%PDF")

    sessions.sweep_sessions(time.monotonic() + sessions.session_ttl_sec() + 1)
    assert _files() == [] and not sessions._COMPLETED


def test_local_uploads_go_when_the_result_is_removed_or_its_id_reused(
    client, held_runs, monkeypatch
) -> None:
    _finish_local_run(client, monkeypatch)
    assert client.post("/api/conductor/sess1/cancel", headers=HEADERS).status_code == 200
    assert _files() == []

    _finish_local_run(client, monkeypatch)
    assert _files()
    assert _start(client, thread_id="sess1").status_code == 200
    assert _files() == []


def test_sweep_expires_sessions_results_and_uploads(client) -> None:
    session = plant_session()
    _upload(client)
    now = time.monotonic()
    sessions._COMPLETED["done1"] = {"_finished_at": now, "_last_seen": now, "owner_token": "t"}
    sessions.sweep_sessions(now + 60)
    assert "sess1" in sessions._SESSIONS and "done1" in sessions._COMPLETED
    sessions.sweep_sessions(session.last_seen + sessions.session_ttl_sec() + 1)
    assert not sessions._SESSIONS and not sessions._COMPLETED and _files() == []


def test_startup_wipes_leftover_uploads(client) -> None:
    user_upload_store.save_upload("old", "upload_0123456789ab", b"%PDF")
    sessions.start_background_cleanup()
    assert _files() == []


def test_cancel_removes_everything_and_needs_the_owner(client) -> None:
    plant_session()
    _upload(client)
    assert client.post("/api/conductor/sess1/cancel").status_code == 403
    assert client.post("/api/conductor/sess1/cancel", headers=HEADERS).status_code == 200
    assert _files() == [] and "sess1" not in sessions._SESSIONS
    assert client.get("/api/conductor/sess1/status", headers=HEADERS).status_code == 404


def test_concurrent_runs_are_capped_and_cancelled_ones_keep_their_slot(
    client, held_runs, monkeypatch
) -> None:
    monkeypatch.setenv("MAYA_MAX_CONCURRENT_RUNS", "2")
    first = _start(client).json()
    assert _start(client).status_code == 200
    assert _start(client).status_code == 429
    owner = {"X-Maya-Owner-Token": first["owner_token"]}
    client.post(f"/api/conductor/{first['session_id']}/cancel", headers=owner)
    assert _start(client).status_code == 429
    held_runs.set()
    _wait_for(lambda: not sessions._ACTIVE_JOBS)
    assert _start(client).status_code == 200


def test_resume_while_running_is_rejected(client, held_runs) -> None:
    started = _start(client).json()
    owner = {"X-Maya-Owner-Token": started["owner_token"]}
    path = f"/api/conductor/{started['session_id']}/resume"
    assert client.post(path, headers=owner, json={"confirmed": True}).status_code == 409


def test_open_sessions_are_capped(client, monkeypatch) -> None:
    monkeypatch.setenv("MAYA_MAX_OPEN_SESSIONS", "1")
    plant_session()
    assert _start(client).status_code == 429
