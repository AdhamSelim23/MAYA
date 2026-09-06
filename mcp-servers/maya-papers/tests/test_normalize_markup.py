"""Tests for title markup normalization."""

from __future__ import annotations

from maya_papers_mcp.normalize import maya_paper_record, strip_title_markup


def test_strip_title_markup() -> None:
    assert strip_title_markup("<i>Hello</i> world") == "Hello world"


def test_maya_paper_record_strips_title_markup() -> None:
    record = maya_paper_record(title="<scp>AI</scp> systems", source_db="openalex")
    assert record["title"] == "AI systems"
