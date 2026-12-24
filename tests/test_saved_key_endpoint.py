"""Local mode: a saved or .env key only ever goes to the base URL it belongs to."""

from __future__ import annotations

import json

import pytest
from helpers import CLIENT_LLM, FAKE_KEY_A, FAKE_KEY_B, FAKE_SERVER_KEY, HEADERS, plant_session

from maya.conductor import llm_settings
from maya.conductor.api import sessions

SAVED_URL = "https://models.example/v1"
OTHER_URL = "http://attacker.example/v1"
NO_KEY = [{}, {"api_key": ""}, {"api_key": None}, {"api_key": "  "}]


@pytest.fixture(params=["file", "env"])
def saved(request, monkeypatch):
    """A key stored for SAVED_URL, in the settings file or only in the environment."""

    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_SERVER_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", SAVED_URL)
    monkeypatch.setenv("OPENAI_MODEL", "fake-model")
    if request.param == "file":
        llm_settings.settings_path().write_text(
            json.dumps({"model": "fake-model", "base_url": SAVED_URL, "api_key": FAKE_SERVER_KEY})
        )
    return request.param


@pytest.fixture()
def jobs(monkeypatch) -> list[sessions.ConductorSession]:
    """Record the session each request would run, without running it."""

    started: list[sessions.ConductorSession] = []

    def record(session, *_args, **_kwargs) -> None:
        started.append(session)
        session.job_running = False
        sessions._release_run_slot(session)

    monkeypatch.setattr(sessions, "_run_job", record)
    return started


def _start(client, **llm):
    body = {"user_prompt": "a question", "client_llm": {"model": "fake-model", **llm}}
    response = client.post("/api/conductor/start", json=body)
    assert response.status_code == 200, response.text


def _resume(client, **llm):
    body = {"confirmed": True, "client_llm": {"model": "fake-model", **llm}}
    response = client.post("/api/conductor/sess1/resume", headers=HEADERS, json=body)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("key", NO_KEY)
def test_start_at_another_url_gets_no_saved_key(client, saved, jobs, key) -> None:
    _start(client, base_url=OTHER_URL, **key)
    assert jobs[0].client_llm_settings["base_url"] == OTHER_URL
    assert jobs[0].client_llm_settings["api_key"] == ""


@pytest.mark.parametrize("url", [SAVED_URL, SAVED_URL + "/", None])
@pytest.mark.parametrize("key", NO_KEY)
def test_start_at_the_saved_url_keeps_the_key(client, saved, jobs, key, url) -> None:
    _start(client, base_url=url, **key)
    assert jobs[0].client_llm_settings["base_url"] == SAVED_URL
    assert jobs[0].client_llm_settings["api_key"] == FAKE_SERVER_KEY


@pytest.mark.parametrize("url", [SAVED_URL, OTHER_URL])
def test_supplied_key_is_kept(client, saved, jobs, url) -> None:
    _start(client, base_url=url, api_key=FAKE_KEY_A)
    assert jobs[0].client_llm_settings["api_key"] == FAKE_KEY_A


@pytest.mark.parametrize("key", NO_KEY)
def test_resume_that_changes_the_url_gets_no_key(client, saved, jobs, key) -> None:
    session = plant_session(kind="g1")
    for before in (None, {"model": "m", "base_url": SAVED_URL, "api_key": FAKE_KEY_B}):
        session.client_llm_settings = before
        _resume(client, base_url=OTHER_URL, **key)
        assert session.client_llm_settings["base_url"] == OTHER_URL
        assert session.client_llm_settings["api_key"] == ""
        # Repeating the new URL must not count as "unchanged, so fill in the saved key".
        _resume(client, base_url=OTHER_URL, **key)
        assert session.client_llm_settings["api_key"] == ""


def test_resume_at_the_same_url_keeps_the_runs_key(client, saved, jobs) -> None:
    session = plant_session(kind="g1")
    session.client_llm_settings = {"model": "m", "base_url": OTHER_URL, "api_key": FAKE_KEY_B}
    _resume(client, base_url=OTHER_URL)
    assert session.client_llm_settings["api_key"] == FAKE_KEY_B


def test_public_mode_never_uses_a_server_key(client, monkeypatch, jobs) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_SERVER_KEY)
    body = {"user_prompt": "a question", "client_llm": {**CLIENT_LLM, "api_key": ""}}
    response = client.post("/api/conductor/start", json=body)
    assert response.status_code == 400 and not jobs
