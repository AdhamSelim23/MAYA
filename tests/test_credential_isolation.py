"""Items 3-5: base URLs, API keys between visitors, and saved keys."""

from __future__ import annotations

import os
import threading

import pytest
from helpers import CLIENT_LLM, CLIENT_MCP, FAKE_KEY_A, FAKE_KEY_B, FAKE_SERVER_KEY

from maya import config
from maya.conductor import llm_settings, llm_settings_probe, mcp_settings, mcp_settings_probe
from maya.conductor.credential_context import session_credentials_context

llm_settings_env = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL")


class _FakeChat:
    """Records the key each call was built with, and overlaps calls on purpose."""

    built: list[dict] = []
    barrier: threading.Barrier | None = None

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.built.append(kwargs)

    def invoke(self, _messages):
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        assert FAKE_KEY_A not in str(dict(os.environ))
        assert FAKE_KEY_B not in str(dict(os.environ))
        return type("Reply", (), {"content": "internal response body"})()


@pytest.fixture()
def fake_chat(monkeypatch: pytest.MonkeyPatch) -> type[_FakeChat]:
    _FakeChat.built = []
    _FakeChat.barrier = None
    monkeypatch.setattr("langchain_openai.ChatOpenAI", _FakeChat)
    return _FakeChat


def test_concurrent_probes_never_share_keys(fake_chat) -> None:
    fake_chat.barrier = threading.Barrier(2)
    results: dict[str, dict] = {}

    def probe(key: str) -> None:
        results[key] = llm_settings_probe.probe_llm_settings({**CLIENT_LLM, "api_key": key})

    threads = [threading.Thread(target=probe, args=(key,)) for key in (FAKE_KEY_A, FAKE_KEY_B)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert all(result["ok"] for result in results.values()), results
    assert sorted(k["api_key"] for k in fake_chat.built) == [FAKE_KEY_A, FAKE_KEY_B]
    assert "OPENAI_API_KEY" not in os.environ


def test_probe_does_not_return_the_response(fake_chat) -> None:
    result = llm_settings_probe.probe_llm_settings(CLIENT_LLM)
    assert result["ok"] and "internal response" not in str(result)


def test_missing_key_never_falls_back_to_the_server_key(monkeypatch, fake_chat) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_SERVER_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://operator.example/v1")
    result = llm_settings_probe.probe_llm_settings({**CLIENT_LLM, "api_key": ""})
    assert result["ok"] is False
    assert fake_chat.built == []
    with session_credentials_context({**CLIENT_LLM, "api_key": ""}, CLIENT_MCP):
        with pytest.raises(ValueError):
            config.build_chat_openai_kwargs()
    with pytest.raises(ValueError):
        config.build_chat_openai_kwargs()  # no active visitor
    with session_credentials_context(CLIENT_LLM, CLIENT_MCP):
        kwargs = config.build_chat_openai_kwargs()
    assert kwargs["api_key"] == FAKE_KEY_A
    assert kwargs["base_url"] == "https://api.openai.com/v1"


def test_start_requires_a_key_when_base_url_is_empty(client) -> None:
    body = {
        "user_prompt": "a question",
        "client_llm": {**CLIENT_LLM, "api_key": ""},
        "client_mcp": CLIENT_MCP,
    }
    response = client.post("/api/conductor/start", json=body)
    assert response.status_code == 400
    assert "key" in response.json()["detail"].lower()


def test_concurrent_runs_see_only_their_own_keys(monkeypatch) -> None:
    from maya.teams.research.mcp.client import mcp_subprocess_env

    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", FAKE_SERVER_KEY)
    monkeypatch.setenv("SOME_FUTURE_SECRET", FAKE_SERVER_KEY)
    monkeypatch.setenv("MAYA_PAPERS_USE_PROXY", FAKE_SERVER_KEY)
    monkeypatch.setenv("MAYA_SITE_ACCESS_CODE", FAKE_SERVER_KEY)
    barrier = threading.Barrier(2)
    seen: dict[str, tuple[dict, dict]] = {}

    def run(key: str) -> None:
        mcp = {
            **CLIENT_MCP,
            "providers": {**CLIENT_MCP["providers"], "semantic_scholar": {"api_key": "s2-" + key}},
        }
        with session_credentials_context({**CLIENT_LLM, "api_key": key}, mcp):
            barrier.wait(timeout=5)
            seen[key] = (config.build_chat_openai_kwargs(), mcp_subprocess_env())
            barrier.wait(timeout=5)

    threads = [threading.Thread(target=run, args=(key,)) for key in (FAKE_KEY_A, FAKE_KEY_B)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for key, other in ((FAKE_KEY_A, FAKE_KEY_B), (FAKE_KEY_B, FAKE_KEY_A)):
        kwargs, env = seen[key]
        assert kwargs["api_key"] == key
        assert env["SEMANTIC_SCHOLAR_API_KEY"] == "s2-" + key
        assert other not in str(env) and FAKE_SERVER_KEY not in str(env)
    assert FAKE_SERVER_KEY not in str(mcp_subprocess_env())  # no active visitor
    assert FAKE_KEY_A not in str(dict(os.environ))


def test_database_probes_do_not_touch_the_environment(monkeypatch) -> None:
    from maya_papers_mcp.runtime_env import getenv

    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", FAKE_SERVER_KEY)
    barrier = threading.Barrier(2)
    seen: dict[str, str | None] = {}

    def fake_search(_provider: str) -> list:
        barrier.wait(timeout=5)
        mail = getenv("UNPAYWALL_EMAIL")
        seen[str(mail)] = getenv("SEMANTIC_SCHOLAR_API_KEY")
        assert "@example" not in str(os.environ.get("UNPAYWALL_EMAIL"))
        return [1]

    monkeypatch.setattr(mcp_settings_probe, "_run_probe_search", fake_search)

    def probe(mail: str) -> None:
        mcp_settings_probe.probe_mcp_settings({**CLIENT_MCP, "unpaywall_email": mail})

    threads = [
        threading.Thread(target=probe, args=(m,)) for m in ("a@example.org", "b@example.org")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(seen) == {"a@example.org", "b@example.org"}
    assert not any(seen.values())


# --- item 3: visitor-chosen endpoints ---------------------------------------


@pytest.mark.parametrize("url", ["http://127.0.0.1:9/v1", "https://evil.example/v1"])
def test_public_base_url_is_refused_on_save_and_start(client, fake_chat, url: str) -> None:
    llm = {**CLIENT_LLM, "base_url": url}
    for query in ("", "?skip_connection_test=1"):
        assert client.put(f"/api/conductor/llm-settings{query}", json=llm).status_code == 400
    start = {"user_prompt": "a question", "client_llm": llm, "client_mcp": CLIENT_MCP}
    assert client.post("/api/conductor/start", json=start).status_code == 400
    assert llm_settings_probe.probe_llm_settings(llm)["ok"] is False
    assert fake_chat.built == []


def test_public_base_url_is_refused_on_resume(client) -> None:
    from helpers import HEADERS, plant_session

    plant_session(kind="g2")
    body = {"client_llm": {**CLIENT_LLM, "base_url": "https://evil.example/v1"}}
    body["client_mcp"] = CLIENT_MCP
    response = client.post("/api/conductor/sess1/resume", headers=HEADERS, json=body)
    assert response.status_code == 400


def test_public_base_url_allow_list(monkeypatch) -> None:
    monkeypatch.setenv(
        "MAYA_LLM_BASE_URL_ALLOWLIST", "https://Gateway.example/v1/, http://plain.example/v1"
    )
    assert config.get_llm_base_url_allowlist() == ["https://gateway.example/v1"]
    assert config.is_allowed_public_base_url("https://gateway.example/v1")
    for bad in (
        "http://plain.example/v1",
        "https://gateway.example/v1/../admin",
        "https://gateway.example.evil/v1",
        "https://gateway.example@evil.example/v1",
        "https://gateway.example:8443/v1",
        "https://gateway.example/v1?x=1",
    ):
        assert not config.is_allowed_public_base_url(bad), bad


def test_public_mode_uses_official_providers_only() -> None:
    doc = mcp_settings.normalize_settings(
        {
            "unpaywall_email": "v@example.org",
            "providers": {
                "arxiv": {"enabled": True, "api_url": "http://127.0.0.1/a"},
                "openalex": {"enabled": False, "api_url": "http://169.254.169.254/"},
                "semantic_scholar": {"enabled": True, "api_url": "https://evil.example"},
            },
        }
    )
    enabled = [pid for pid, cfg in doc["providers"].items() if cfg["enabled"]]
    assert enabled == ["openalex"]
    env = mcp_settings.mcp_settings_env_overlay(doc)
    assert env["MAYA_PAPERS_SEARCH_SOURCES"] == "openalex"
    assert not any(bad in str((doc, env)) for bad in ("127.0.0.1", "169.254", "evil"))


# --- item 5: saved keys in local mode ----------------------------------------


@pytest.fixture()
def local_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    # Saving applies settings to the environment; make sure it is undone.
    for name in llm_settings_env:
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def test_saved_llm_key_stays_with_its_base_url(local_mode) -> None:
    saved = {"model": "m", "base_url": "https://api.good.example/v1", "api_key": FAKE_KEY_A}

    def prepare(base_url: str | None) -> str:
        form = {"model": "m2", "api_key": ""}
        if base_url is not None:
            form["base_url"] = base_url
        return llm_settings.prepare_llm_settings_for_save(form, preserve_secrets_from=dict(saved))[
            "api_key"
        ]

    assert prepare("https://api.good.example/v1/") == FAKE_KEY_A
    assert prepare(None) == FAKE_KEY_A
    for other in ("", "http://attacker.example/v1", "http://api.good.example/v1"):
        assert prepare(other) == ""


def test_changing_base_url_over_http_does_not_send_the_saved_key(
    local_mode, client, fake_chat
) -> None:
    good = {"model": "m", "base_url": "", "api_key": FAKE_KEY_A}
    assert client.put("/api/conductor/llm-settings", json=good).status_code == 200
    fake_chat.built.clear()
    evil = {"model": "m", "base_url": "http://attacker.example/v1", "api_key": ""}
    client.put("/api/conductor/llm-settings", json=evil)
    assert FAKE_KEY_A not in str(fake_chat.built)


def test_saved_provider_key_stays_with_its_api_url(local_mode, monkeypatch) -> None:
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", FAKE_SERVER_KEY)
    saved = {
        "unpaywall_email": "me@example.org",
        "providers": {"semantic_scholar": {"enabled": True, "api_key": "fake-s2-key-saved"}},
    }
    form = {
        "unpaywall_email": "me@example.org",
        "providers": {"semantic_scholar": {"enabled": True, "api_url": "https://evil.example"}},
    }
    doc = mcp_settings.prepare_mcp_settings_for_save(form, preserve_secrets_from=saved)
    overlay = mcp_settings.mcp_settings_env_overlay(doc)
    assert "fake-s2-key-saved" not in str((doc, overlay))
    assert FAKE_SERVER_KEY not in str((doc, overlay))


def test_local_probe_does_not_change_the_environment(local_mode, monkeypatch, fake_chat) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_SERVER_KEY)
    before = dict(os.environ)
    llm_settings_probe.probe_llm_settings({**CLIENT_LLM, "base_url": "http://localhost:1/v1"})
    assert dict(os.environ) == before
