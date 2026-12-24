"""A paper read from its abstract only must be labelled that way, everywhere."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from maya.teams.results.agents.draft_generator import _draft_payload
from maya.teams.results.agents.researcher import analyze_paper
from maya.teams.results.paper_views import build_paper_views

ABSTRACT = "We review forty studies of tutoring systems. Evidence on learning gains is mixed."
QUOTE = "Evidence on learning gains is mixed."
PAPER = {
    "candidate": {
        "candidate_id": "c1",
        "title": "Tutoring systems",
        "abstract": "",
        "doi": "10.1000/x",
        "source_db": "openalex",
    },
    "relevance_score": 0.9,
}


class Model:
    """Quotes the last section it was given, as a real model would."""

    def __init__(self) -> None:
        self.systems: list[str] = []
        self.users: list[str] = []

    def invoke(self, messages):
        self.systems.append(str(messages[0].content))
        self.users.append(str(messages[1].content))
        full_text = json.loads(self.users[-1])["full_text"]
        section = full_text.rpartition("### [")[2].partition("]")[0]
        found = {"section_id": section, "quote": QUOTE, "what_it_is": "f", "why_relevant": "r"}
        reply = {"executive_summary": "Mixed.", "sections_read": [section], "highlights": [found]}
        return AIMessage(content=json.dumps(reply))


def _analyse(source: str, sections: list[dict]):
    async def papers_server(_tool: str, _args: dict):
        return {"paper": {"title": "Tutoring systems", "source": source, "sections": sections}}

    model = Model()
    analysis, failed, document, _ = analyze_paper(
        PAPER, {"user_prompt": "AI in education"}, tool_caller=papers_server, model=model
    )
    assert failed is None
    return analysis, document, model


def _section(text: str = ABSTRACT, title: str = "Body", order: int = 0) -> dict:
    return {"section_id": f"sec_{order}", "title": title, "text": text, "order": order}


@pytest.mark.parametrize("source", ["openalex_abstract", "openalex+unpaywall_abstract"])
def test_abstract_from_the_papers_server_is_labelled(source) -> None:
    analysis, document, model = _analyse(source, [_section()])

    assert analysis["fulltext_access"] == "abstract_only"
    assert analysis["analysis_status"] == "ok"
    assert [h["quote"] for h in analysis["highlights"]] == [QUOTE]
    # The model is told, and is not asked for a full paper's worth of highlights.
    assert "Only the paper ABSTRACT is available" in model.systems[0]
    assert "limited to the abstract" in model.users[0]
    assert len(model.systems) == 1

    view = build_paper_views([analysis], {"c1": document}, rank_order=None, find_pdf_links=False)[0]
    assert view["fulltext_access"] == "abstract_only"


def test_repeated_abstract_is_sent_once() -> None:
    sections = [_section(title="Abstract"), _section(order=1)]
    _, document, _ = _analyse("openalex_abstract", sections)
    assert [(s["section_id"], s["text"]) for s in document["sections"]] == [
        ("sec_abstract", ABSTRACT)
    ]


@pytest.mark.parametrize("source", ["unpaywall", "openalex_tei", "europepmc", "mcp_papers"])
def test_full_text_keeps_its_label(source) -> None:
    analysis, _, model = _analyse(source, [_section()])
    assert analysis["fulltext_access"] == "full_pdf"
    assert "Read the full paper text" in model.systems[0]


def test_draft_writer_is_told_which_papers_are_abstracts() -> None:
    abstract, _, _ = _analyse("openalex_abstract", [_section()])
    full, _, _ = _analyse("unpaywall", [_section()])
    papers = json.loads(_draft_payload([abstract, full], {"user_prompt": "q"}, []))["papers"]
    assert [p["fulltext_access"] for p in papers] == ["abstract_only", "full_pdf"]
