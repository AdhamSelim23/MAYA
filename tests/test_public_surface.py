"""Items 10-13: rate limits, startup checks, safe errors and hidden endpoints."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from helpers import CLIENT_LLM, FAKE_KEY_A, HEADERS, plant_session
from starlette.requests import Request

from maya.conductor.api import rate_limit, sessions, site_auth
from maya.conductor.api.startup_checks import UnsafeStartupError, check_startup_config
from maya.safe_errors import GENERIC_MESSAGE, public_message

STRONG_SECRET = "fake-secret-" + "x" * 40


def _request(xff: list[str], peer: str = "10.9.9.9") -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in xff]
    headers.append((b"x-real-ip", b"6.6.6.6"))
    return Request({"type": "http", "headers": headers, "client": (peer, 1)})


# --- item 10 ------------------------------------------------------------------


def test_forwarded_header_is_ignored_without_trusted_proxies() -> None:
    assert rate_limit.client_ip(_request(["1.2.3.4"])) == "10.9.9.9"


def test_only_entries_written_by_trusted_proxies_count(monkeypatch) -> None:
    monkeypatch.setenv("MAYA_TRUSTED_PROXY_HOPS", "3")
    real = "203.0.113.7, 172.70.0.1, 10.0.0.1"
    assert rate_limit.client_ip(_request([real])) == "203.0.113.7"
    assert rate_limit.client_ip(_request([f"1.1.1.1, 2.2.2.2, {real}"])) == "203.0.113.7"
    assert rate_limit.client_ip(_request(["1.1.1.1", real])) == "203.0.113.7"
    # Too few or unreadable entries: use the connection, never the client's text.
    assert rate_limit.client_ip(_request(["1.1.1.1"])) == "10.9.9.9"
    assert rate_limit.client_ip(_request(["evil, 172.70.0.1, 10.0.0.1"])) == "10.9.9.9"


def test_ipv6_clients_are_grouped_by_network() -> None:
    a = rate_limit.client_ip(_request([], peer="2001:db8:1:2::1"))
    b = rate_limit.client_ip(_request([], peer="2001:db8:1:2:ffff::9"))
    assert a == b


def test_old_buckets_are_pruned(monkeypatch) -> None:
    counter = rate_limit._WindowCounter()
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    for index in range(50):
        counter.hit(f"ip{index}", limit=5, window_sec=60)
    now[0] += 1000
    counter.hit("new", limit=5, window_sec=60)
    assert set(counter._events) == {"new"}


def test_failed_logins_are_limited_across_addresses(client, monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "_COUNTER", rate_limit._WindowCounter())
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "fake-code")
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", STRONG_SECRET)
    monkeypatch.setenv("MAYA_RL_LOGIN_FAILURES_PER_HOUR", "3")

    def login(code: str) -> int:
        return client.post("/api/auth/login", json={"access_code": code}).status_code

    assert login("fake-code") == 200
    assert [login("wrong") for _ in range(4)] == [401, 401, 401, 429]
    assert login("fake-code") == 429


# --- item 11 and start checks of item 5 ----------------------------------------


@pytest.fixture()
def strict(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.delenv("MAYA_ALLOW_INSECURE_OPEN_ACCESS")
    monkeypatch.delenv("UVICORN_HOST", raising=False)
    return monkeypatch


def test_public_mode_fails_closed(strict) -> None:
    from maya.conductor.api.server import app

    with pytest.raises(UnsafeStartupError, match="MAYA_SITE_ACCESS_CODE"):
        with TestClient(app):
            pass
    strict.setenv("MAYA_SITE_ACCESS_CODE", "fake-code")
    for secret in ("", "short", "fake-code"):
        strict.setenv("MAYA_SITE_AUTH_SECRET", secret)
        with pytest.raises(UnsafeStartupError, match="MAYA_SITE_AUTH_SECRET"):
            check_startup_config([])
    strict.setenv("MAYA_SITE_AUTH_SECRET", STRONG_SECRET)
    check_startup_config([])


def test_open_demo_needs_an_explicit_override(strict) -> None:
    strict.setenv("MAYA_ALLOW_INSECURE_OPEN_ACCESS", "1")
    check_startup_config([])


@pytest.mark.parametrize(
    ("argv", "safe"),
    [
        ([], True),
        (["--host", "127.0.0.1"], True),
        (["--host=localhost"], True),
        (["--host", "::1"], True),
        (["--host", "0.0.0.0"], False),
        (["--host=0.0.0.0", "--port", "1"], False),
        (["--host", "192.168.1.5"], False),
        (["--host", "::"], False),
        (["-b", "0.0.0.0:8000"], False),
        (["--bind=127.0.0.1:8000"], True),
    ],
)
def test_local_mode_only_listens_on_loopback_without_a_code(strict, argv, safe) -> None:
    strict.setenv("MAYA_MEMORY_ENABLED", "1")
    if safe:
        check_startup_config(argv)
    else:
        with pytest.raises(UnsafeStartupError):
            check_startup_config(argv)
        strict.setenv("MAYA_SITE_ACCESS_CODE", "fake-code")
        check_startup_config(argv)


def test_cookie_secret_is_not_derived_from_the_code(monkeypatch) -> None:
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "fake-code")
    token = site_auth.create_session_token()
    assert site_auth.validate_session_token(token)
    monkeypatch.setattr(site_auth, "_PROCESS_SECRET", "another process")
    assert not site_auth.validate_session_token(token)


def test_changing_the_code_signs_everyone_out(monkeypatch) -> None:
    monkeypatch.setenv("MAYA_SITE_AUTH_SECRET", STRONG_SECRET)
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "fake-code")
    token = site_auth.create_session_token()
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", "fake-code-2")
    assert not site_auth.validate_session_token(token)


def test_public_startup_removes_server_credentials(monkeypatch) -> None:
    import os

    from maya.conductor.api.server import app

    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake-server-000000")
    monkeypatch.setenv("MAYA_PAPERS_USE_PROXY", "1")
    with TestClient(app):
        assert "OPENAI_API_KEY" not in os.environ
        assert "MAYA_PAPERS_USE_PROXY" not in os.environ


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("localhost:8002", True),
        ("127.0.0.1:8002", True),
        ("[::1]:8002", True),
        ("192.168.1.5:8002", True),
        ("evil.example", False),
        ("localhost.evil.example", False),
        ("127.0.0.1.evil.example", False),
    ],
)
def test_local_mode_rejects_foreign_host_names(client, monkeypatch, host: str, ok: bool) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    response = client.get("/api/health", headers={"host": host})
    assert response.status_code == (200 if ok else 400)


def test_public_hosts_can_be_restricted(client, monkeypatch) -> None:
    assert client.get("/api/health", headers={"host": "any.example"}).status_code == 200
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "maya.example")
    assert client.get("/api/health", headers={"host": "any.example"}).status_code == 400
    assert client.get("/api/health", headers={"host": "maya.example"}).status_code == 200


# --- item 12 ------------------------------------------------------------------

SECRETS = f"GET https://x.test/?api_key={FAKE_KEY_A} in /home/maya/app/data/llm.json"


@pytest.mark.parametrize("error", [RuntimeError(SECRETS), ValueError(SECRETS), KeyError(SECRETS)])
def test_unexpected_errors_are_generic_in_response_and_redacted_in_log(
    client, monkeypatch, caplog, error: Exception
) -> None:
    plant_session()

    def boom(*_a, **_k):
        raise error

    monkeypatch.setattr(logging.getLogger("maya"), "propagate", True)
    monkeypatch.setattr(sessions, "_state_for_export", boom)
    for path in ("run-report.pdf", "token-usage.pdf"):
        response = client.get(f"/api/conductor/sess1/{path}", headers=HEADERS)
        assert response.status_code == 502
        assert response.json() == {"detail": "The PDF could not be prepared."}
    monkeypatch.setattr(sessions, "get_status", boom)
    assert client.get("/api/conductor/sess1/status").json() == {"detail": GENERIC_MESSAGE}
    assert "request failed" in caplog.text
    assert FAKE_KEY_A not in caplog.text and "/home/maya" not in caplog.text


def test_llm_errors_are_described_without_their_text() -> None:
    import openai

    error = openai.AuthenticationError.__new__(openai.AuthenticationError)
    Exception.__init__(error, f"Incorrect API key: {FAKE_KEY_A}")
    error.status_code = 401
    message = public_message(error)
    assert "rejected the API key" in message and FAKE_KEY_A not in message


def test_validation_errors_do_not_echo_input(client) -> None:
    body = {"model": ["x"], "api_key": FAKE_KEY_A}
    response = client.put("/api/conductor/llm-settings", json=body)
    assert response.status_code == 422
    assert FAKE_KEY_A not in response.text
    assert "model" in response.json()["detail"]


def test_responses_contain_no_server_paths(client, monkeypatch) -> None:
    monkeypatch.setenv("MAYA_MCP_COMMAND", "/opt/secret-place/python -m maya_papers_mcp")
    for mode in ("0", "1"):
        monkeypatch.setenv("MAYA_MEMORY_ENABLED", mode)
        monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
        for path in ("readiness", "llm-settings", "mcp-settings", "research-settings"):
            text = client.get(f"/api/conductor/{path}").text
            assert "settings_path" not in text and "secret-place" not in text
            assert ".json" not in text


# --- item 13 ------------------------------------------------------------------


def test_debug_endpoints_do_not_exist_in_public_mode(client) -> None:
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/", "/api/conductor/memory/thread/x"):
        assert client.get(path).status_code == 404, path
    probe = client.post("/api/conductor/mcp-probe", json={"query": "abc"})
    assert probe.status_code == 404


def test_debug_endpoints_stay_available_locally(client, monkeypatch) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_single_team_servers_refuse_public_mode() -> None:
    from maya.teams.research.api.server import app as research_app
    from maya.teams.results.api.server import app as results_app

    for app in (research_app, results_app):
        with pytest.raises(UnsafeStartupError), TestClient(app):
            pass


def test_settings_save_error_has_no_key(client, monkeypatch) -> None:
    def boom(**_kwargs):
        raise RuntimeError(f"bad key {FAKE_KEY_A}")

    monkeypatch.setattr("langchain_openai.ChatOpenAI", boom)
    response = client.put("/api/conductor/llm-settings", json=CLIENT_LLM)
    assert response.status_code == 400
    assert FAKE_KEY_A not in response.text
