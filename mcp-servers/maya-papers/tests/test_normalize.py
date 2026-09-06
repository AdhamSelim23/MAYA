"""Tests for normalize helpers."""

from __future__ import annotations

from maya_papers_mcp.normalize import (
    make_sections_from_text,
    normalize_doi,
    parse_arxiv_id_from_url,
)


def test_normalize_doi() -> None:
    assert normalize_doi("https://doi.org/10.1/2") == "10.1/2"


def test_parse_arxiv_id() -> None:
    assert parse_arxiv_id_from_url("https://arxiv.org/abs/2401.12345v2") == "2401.12345v2"


def test_make_sections() -> None:
    sections = make_sections_from_text("Body text here.", abstract="Abs")
    assert sections[0]["title"] == "Abstract"
    assert "Body" in sections[1]["title"] or sections[1]["text"]
