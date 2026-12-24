"""
The whole workflow over HTTP: G1, G2, G3 with an uploaded PDF, results, downloads.

Runs the real graphs; only the language model and the papers server are replaced.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time

import pytest
from helpers import CLIENT_LLM, CLIENT_MCP, FAKE_KEY_A, make_pdf
from langchain_core.messages import AIMessage

from maya.conductor.api import sessions, user_upload_store


class FakeModel:
    """Answers each agent with the JSON it asks for, recognised by its system prompt."""

    keys: set[str] = set()
    full_texts: list[str] = []

    def __init__(self, **kwargs) -> None:
        self.keys.add(str(kwargs.get("api_key")))

    def invoke(self, messages):
        system, user = str(messages[0].content), str(messages[1].content)
        if "Researcher" in system:
            self.full_texts.append(user.partition('"full_text":')[2])
        ids = list(dict.fromkeys(re.findall(r'"candidate_id": "([^"]+)"', user)))
        if "Prompt Handler" in system:
            reply = {
                "prompt_variants": [
                    {"id": f"v{i}", "label": f"V{i}", "interpretation_text": "solar cells"}
                    for i in range(3)
                ],
                "tags": [{"id": "t1", "label": "solar", "search_terms": ["solar cells"]}],
                "relevance_form_draft": {
                    "criteria": [{"id": "c1", "name": "Fit", "description": "d", "weight": 1.0}]
                },
            }
        elif "Grader" in system:
            reply = {"decisions": [{"candidate_id": c, "decision": "keep"} for c in ids]}
        elif "Scorer" in system:
            reply = {"scores": [{"candidate_id": c, "criterion_scores": {"c1": 0.9}} for c in ids]}
        elif "Researcher" in system:
            full_text = user.partition('"full_text":')[2]
            before = full_text.partition("A short study of things.")[0]
            sections = re.findall(r"### \[([^\]]+)\]", before)
            quote = {
                "section_id": sections[-1] if sections else "",
                "quote": "A short study of things.",
                "what_it_is": "finding",
                "why_relevant": "fits",
            }
            found = [quote] if quote["quote"] in full_text else []
            reply = {"executive_summary": "It works.", "sections_read": [], "highlights": found}
        elif "Draft Generator" in system:
            reply = {"draft_markdown": "# Draft", "ranked_papers": []}
        elif "Research Manager" in system:
            reply = {"tasks": []}
        else:
            reply = {"tags": [{"id": "t1", "label": "solar"}]}
        return AIMessage(content=json.dumps(reply))


@pytest.fixture()
def fake_world(monkeypatch: pytest.MonkeyPatch) -> None:
    async def papers_server(tool: str, _args: dict):
        if tool == "search_papers":
            return {
                "results": [
                    {
                        "id": "openalex:W1",
                        "title": "Solar cells in practice",
                        "abstract": "A study of solar cells and solar cells.",
                        "url": "https://openalex.org/W1",
                        "source_db": "openalex",
                    }
                ]
            }
        return {
            "title": "Solar cells",
            "sections": [{"title": "Body", "text": "Solar cells work."}],
        }

    FakeModel.keys = set()
    FakeModel.full_texts = []
    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeModel)
    monkeypatch.setattr("maya.teams.research.mcp.search.call_tool", papers_server)
    monkeypatch.setattr("maya.teams.results.mcp.fetch.call_results_tool", papers_server)


def _run(client, *, public: bool) -> tuple[str, dict, dict]:
    creds = {"client_llm": CLIENT_LLM, "client_mcp": CLIENT_MCP} if public else {}
    started = client.post(
        "/api/conductor/start", json={"user_prompt": "Do solar cells work?", **creds}
    )
    assert started.status_code == 200, started.text
    sid = started.json()["session_id"]
    headers = {"X-Maya-Owner-Token": started.json()["owner_token"]}

    def wait(step: str) -> dict:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            data = client.get(f"/api/conductor/{sid}/status", headers=headers).json()
            assert data["step"] != "failed", data.get("job_error")
            if data["step"] == step and not data["job_running"]:
                return data
            time.sleep(0.03)
        raise AssertionError(f"never reached {step}: {data['step']} {data['progress']}")

    def resume(payload: dict) -> None:
        body = {**payload, **creds}
        response = client.post(f"/api/conductor/{sid}/resume", headers=headers, json=body)
        assert response.status_code == 200, response.text

    at_g1 = wait("g1")
    resume(
        {
            "confirmed": True,
            "prompt_variants": at_g1["g1"]["prompt_variants"],
            "selected_variant_ids": ["v0"],
            "tags": at_g1["g1"]["tags"],
            "extraction_scheme": at_g1["example_extraction_scheme"],
        }
    )
    resume({"relevance_form": wait("g2")["g2"]["relevance_form_draft"]})
    offered = [p["candidate"]["candidate_id"] for p in wait("g3")["g3"]["papers_offered"]]
    upload = client.post(
        f"/api/conductor/{sid}/uploads",
        headers=headers,
        files={"file": ("mine.pdf", make_pdf(), "application/pdf")},
        data={"title": "My upload"},
    )
    assert upload.status_code == 200, upload.text
    mine = upload.json()["candidate_id"]
    resume({"confirmed": True, "selected_candidate_ids": [offered[0], mine]})
    return sid, headers, {"wait": wait, "resume": resume, "mine": mine}


def _check_results(client, sid: str, headers: dict, data: dict, mine: str) -> None:
    analysed = {view["candidate_id"] for view in data["results_report"]["paper_views"]}
    assert mine in analysed and len(analysed) == 2
    upload = next(v for v in data["results_report"]["paper_views"] if v["candidate_id"] == mine)
    assert upload["analysis_status"] == "ok", upload.get("error")
    assert upload["fulltext_access"] == "user_upload" and upload["executive_summary"]
    assert [h["quote"] for h in upload["highlights"]] == ["A short study of things."]
    # The researcher was given the text of the PDF, not just its title.
    assert any("A short study of things." in text for text in FakeModel.full_texts)
    for name in ("run-report.pdf", "token-usage.pdf"):
        url = f"/api/conductor/{sid}/{name}"
        response = client.get(url, headers=headers)
        assert response.status_code == 200 and response.content.startswith(b"%PDF")
        assert client.get(url).status_code == 403


def test_public_run(client, fake_world, monkeypatch, caplog) -> None:
    monkeypatch.setattr(logging.getLogger("maya"), "propagate", True)
    caplog.set_level(logging.DEBUG)
    sid, headers, flow = _run(client, public=True)
    data = flow["wait"]("done")
    _check_results(client, sid, headers, data, flow["mine"])

    assert FakeModel.keys == {FAKE_KEY_A}
    assert FAKE_KEY_A not in json.dumps(data) + caplog.text + str(dict(os.environ))
    assert not list(user_upload_store._UPLOAD_ROOT.glob("*"))
    gone = client.get(f"/api/conductor/{sid}/papers/{flow['mine']}/pdf", headers=headers)
    assert data["uploads_available"] is False
    assert gone.status_code == 400 and "deleted" in gone.json()["detail"]
    assert not sessions._ACTIVE_JOBS and sid not in sessions._SESSIONS


def test_local_run_saves_to_memory(client, fake_world, monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("MAYA_MEMORY_ENABLED", "1")
    monkeypatch.setenv("MAYA_MEMORY_PATH", str(tmp_path / "memory.sqlite"))
    monkeypatch.setenv("MAYA_ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY_A)
    sid, headers, flow = _run(client, public=False)
    data = flow["wait"]("g_confirm")
    _check_results(client, sid, headers, data, flow["mine"])
    upload_url = f"/api/conductor/{sid}/papers/{flow['mine']}/pdf"
    assert client.get(upload_url, headers=headers).status_code == 200

    flow["resume"]({"confirmed": True, "storage_mode": "compact", "thread_id": "my-thread"})
    done = flow["wait"]("done")
    assert done["session_id"] == sid and done["thread_id"] == "my-thread"
    # The user's own computer: the upload stays available with the results.
    assert client.get(upload_url, headers=headers).status_code == 200
    status = client.get("/api/conductor/memory/thread/my-thread").json()
    assert status["used_before"] is True
