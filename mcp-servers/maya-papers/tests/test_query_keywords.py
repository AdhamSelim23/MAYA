"""Tests for search keyword extraction."""

from __future__ import annotations

from maya_papers_mcp.arxiv_client import build_arxiv_search_query
from maya_papers_mcp.query_keywords import compose_arxiv_search_query, extract_search_keywords


def test_strips_focuses_on_prefix() -> None:
    text = (
        "Focuses on accuracy, correctness, and functional effectiveness of "
        "LLM-generated code across programming languages"
    )
    terms = extract_search_keywords(text, max_terms=6)
    assert "Focuses" not in terms
    assert "focuses" not in [t.lower() for t in terms]
    assert "LLM" in terms or "LLM-generated" in " ".join(terms)


def test_arxiv_query_no_focuses_term() -> None:
    q = build_arxiv_search_query(
        "Focuses on accuracy and LLM-generated code HumanEval MBPP"
    )
    assert "Focuses" not in q
    assert "HumanEval" in q or "MBPP" in q


def test_arxiv_query_uses_spaced_and_not_plus_and() -> None:
    q = build_arxiv_search_query("LLM GPT GPU MBPP codex pass@k latency accuracy")
    assert "+AND+" not in q
    assert " AND " in q or " OR " in q
    assert "MBPP" in q


def test_compose_prefers_benchmark_pair() -> None:
    q = compose_arxiv_search_query(
        ["LLM", "GPT", "GPU", "MBPP", "codex", "pass@k"]
    )
    assert "MBPP" in q and "codex" in q
    assert " AND " in q


def test_harvest_benchmarks_from_long_query() -> None:
    text = (
        "MBPP HumanEval BigCodeBench bug repair LLM GPT-4 vs Claude "
        "Papers systematically evaluate"
    )
    from maya_papers_mcp.query_keywords import compose_arxiv_search_query, harvest_benchmark_terms

    benches = harvest_benchmark_terms(text)
    assert "HumanEval" in benches or "MBPP" in benches
    q = compose_arxiv_search_query(benches[:2] if len(benches) >= 2 else benches)
    assert "HumanEval" in q or "MBPP" in q
    assert "GPT-4 API" not in q


def test_compose_quotes_multiword_terms() -> None:
    from maya_papers_mcp.query_keywords import compose_arxiv_search_query

    q = compose_arxiv_search_query(["HumanEval", "code generation"])
    assert "HumanEval" in q
    assert '"' in q or "AND" in q


def test_compose_avoids_dataset_or_flood() -> None:
    q = compose_arxiv_search_query(
        ["dataset", "benchmark", "evaluation", "comparative", "measuring"]
    )
    assert "dataset" not in q.lower()
    assert "cs.CL" in q or " AND " in q


def test_harvest_topic_terms() -> None:
    from maya_papers_mcp.query_keywords import harvest_topic_terms

    topics = harvest_topic_terms(
        "LLM latency benchmark throughput quantization pruning FLOPs"
    )
    assert "latency" in [t.lower() for t in topics]
    assert "quantization" in [t.lower() for t in topics]


def test_sanitize_rejects_prose_phrase_labels() -> None:
    from maya_papers_mcp.query_keywords import sanitize_arxiv_term

    assert sanitize_arxiv_term("GPU requirements") is None
    assert sanitize_arxiv_term("energy consumption") is None
    assert sanitize_arxiv_term("FLOPs") == "FLOPs"
    assert sanitize_arxiv_term("quantization") == "quantization"
    assert sanitize_arxiv_term("Real-time") is None
    assert sanitize_arxiv_term("inference") == "inference"
