"""Builders shared by the API security tests. All keys here are fake."""

from __future__ import annotations

import fitz

from maya.conductor.api import sessions

OWNER = "owner-token-for-tests"
HEADERS = {"X-Maya-Owner-Token": OWNER}
FAKE_KEY_A = "sk-fake-visitor-a-000000"
FAKE_KEY_B = "sk-fake-visitor-b-000000"
FAKE_SERVER_KEY = "sk-fake-server-000000"

CLIENT_LLM = {"model": "fake-model", "base_url": "", "api_key": FAKE_KEY_A}
CLIENT_MCP = {
    "unpaywall_email": "visitor@example.org",
    "providers": {"openalex": {"enabled": True}},
}


def paper(cid: str = "p1", **extra) -> dict:
    candidate = {
        "candidate_id": cid,
        "title": f"Paper {cid}",
        "abstract": "",
        "source_db": "openalex",
        "found_by_task_id": "t",
        **extra,
    }
    return {
        "candidate": candidate,
        "relevance_score": 0.5,
        "criterion_scores": {},
        "tag_ids": [],
        "extracted": {},
        "scorer_rationale": "",
    }


def plant_session(sid: str = "sess1", *, kind: str | None = "g3", **state):
    """Register a session paused at a gate, owned by ``OWNER``."""

    session = sessions.ConductorSession(
        session_id=sid,
        state=sessions._placeholder_state(sid, "question"),
        progress=sessions._initial_progress(),
        owner_token=OWNER,
    )
    if kind:
        session.state["pending_interrupt"] = {"kind": kind, "team": "team2", "payload": {}}
    session.state.update(state)
    sessions._SESSIONS[sid] = session
    return session


def make_pdf(text: str = "Abstract\nA short study of things.", pages: int = 1) -> bytes:
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page().insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data
