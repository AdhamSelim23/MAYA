"""The page must get answers while Team 2 works, however slow the paper databases are."""

from __future__ import annotations

import threading

import pytest
from helpers import HEADERS, paper, plant_session

from maya.conductor.api import sessions
from maya.conductor.progress import ProgressTracker
from maya.teams.results import paper_views
from maya.teams.results.agents.draft_generator import build_incremental_results_report


def _analysis(cid: str, access: str = "full_pdf") -> dict:
    return {
        "candidate_id": cid,
        "scored_paper": paper(cid, doi=f"10.1234/{cid}"),
        "analysis_status": "ok",
        "executive_summary": "s",
        "highlights": [],
        "fulltext_access": access,
    }


@pytest.fixture()
def lookups(monkeypatch) -> list[str]:
    asked: list[str] = []

    def resolve(*, doi, **_kwargs):
        asked.append(doi)
        return "https://papers.example/a.pdf", "unpaywall", None

    monkeypatch.setattr("maya_papers_mcp.fulltext.resolve_pdf_url", resolve)
    return asked


def test_status_answers_while_partial_results_are_built(client, monkeypatch) -> None:
    session = plant_session(kind=None, phase="team2", research_report={"ranked_papers": []})
    building, release = threading.Event(), threading.Event()

    def slow_report(**_kwargs):
        building.set()
        release.wait(10)
        return {"incremental": True}

    monkeypatch.setattr(sessions, "build_incremental_results_report", slow_report)
    monkeypatch.setattr(ProgressTracker, "accumulated_team2", lambda self: ([_analysis("a")], []))
    finished = threading.Event()

    def work(on_progress, tracker):
        on_progress(tracker.to_progress())
        finished.set()
        return {**session.state, "phase": "failed", "error": "end of test"}

    sessions._claim_run_slot(session)
    session.job_running = True
    sessions._run_job(session, work)
    try:
        assert building.wait(5)
        answer: list[int] = []
        poll = threading.Thread(
            target=lambda: answer.append(
                client.get("/api/conductor/sess1/status", headers=HEADERS).status_code
            ),
            daemon=True,
        )
        poll.start()
        poll.join(3)
        assert answer == [200], "status request was blocked by the report"
    finally:
        release.set()
    assert finished.wait(5)


def test_partial_results_never_go_online(lookups) -> None:
    report = build_incremental_results_report(
        research_report={"ranked_papers": []},
        paper_analyses=[_analysis("a")],
        failed_tasks=[],
        papers_selected=2,
    )
    assert [view["candidate_id"] for view in report["paper_views"]] == ["a"]
    assert lookups == []


def test_final_results_look_up_only_links_they_show(lookups) -> None:
    views = paper_views.build_paper_views([_analysis("a"), _analysis("b", "abstract_only")], {})
    assert lookups == ["10.1234/a"]
    assert {v["candidate_id"]: v.get("pdf_url") for v in views} == {
        "a": "https://papers.example/a.pdf",
        "b": None,
    }


def test_download_skips_the_stored_openalex_link_without_its_key(client, monkeypatch) -> None:
    stored = "https://content.openalex.org/works/W1.pdf"
    view = {"candidate_id": "a", "title": "A", "doi": "10.1234/a", "pdf_url": stored}
    plant_session(kind=None, phase="done", results_report={"paper_views": [view]})
    with_key = f"{stored}?api_key=fake"
    monkeypatch.setattr(
        "maya_papers_mcp.fulltext.collect_pdf_url_candidates",
        lambda **_kwargs: [(with_key, "openalex_content", None)],
    )
    tried: list[str] = []

    def fetch(url, *, source=""):
        tried.append(url)
        return b"%PDF-1.4"

    monkeypatch.setattr(sessions, "fetch_pdf_bytes", fetch)
    response = client.get("/api/conductor/sess1/papers/a/pdf", headers=HEADERS)
    assert response.status_code == 200 and tried == [with_key]
