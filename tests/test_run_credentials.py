"""Per-run credential registry isolation."""

from __future__ import annotations

from maya.conductor import run_credentials as rc


def test_register_and_unregister_isolates_bundles() -> None:
    a = rc.register_run_credentials(
        {"model": "a", "api_key": "key-a"},
        {"unpaywall_email": "a@example.com"},
        {"grader_mode": "strict"},
    )
    b = rc.register_run_credentials(
        {"model": "b", "api_key": "key-b"},
        {"unpaywall_email": "b@example.com"},
        {"grader_mode": "open"},
    )
    try:
        assert a != b
        assert rc.get_bundle(a).llm_settings["api_key"] == "key-a"
        assert rc.get_bundle(b).llm_settings["api_key"] == "key-b"
        assert rc.get_bundle(a).research_settings["grader_mode"] == "strict"
        assert rc.get_bundle(b).research_settings["grader_mode"] == "open"
    finally:
        rc.unregister_run_credentials(a)
        rc.unregister_run_credentials(b)

    assert rc.get_bundle(a) is None
    assert rc.get_bundle(b) is None


def test_bind_run_credentials_sets_active_context() -> None:
    with rc.bind_run_credentials(
        {"model": "ctx", "api_key": "secret"},
        None,
        {"grader_mode": "balanced"},
    ) as cred_id:
        assert rc.get_active_cred_id() == cred_id
        assert rc.get_active_llm_settings()["api_key"] == "secret"
        assert rc.get_active_research_settings()["grader_mode"] == "balanced"

    assert rc.get_active_cred_id() is None
    assert rc.get_bundle(cred_id) is None
