"""
Per-task arXiv ``search_query`` strings for parallel Searchers.

Collects candidate terms from the full task context (prompt, tags, variant),
then ``compose_arxiv_search_query`` picks the two most specific — angle tag
labels like ``Real-time`` must not block stronger prompt terms (FLOPs, latency).
"""

from __future__ import annotations

from maya.teams.research.schemas.types import PromptVariant, Tag
from maya.teams.research.search_keywords import extract_search_keywords


def _combined_tag_text(
    anchor_tags: list[Tag],
    angle_tags: list[Tag],
    variant: PromptVariant | None,
    user_prompt: str,
) -> str:
    parts: list[str] = [user_prompt]
    if variant:
        parts.append(variant.get("interpretation_text") or "")
    for tag in anchor_tags + angle_tags:
        parts.append(tag.get("label") or "")
        parts.append(tag.get("description") or "")
        parts.extend(tag.get("search_terms") or [])
    return " ".join(p for p in parts if p)


def _unique_terms(terms: list[str], *, cap: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in terms:
        t = str(raw).strip()
        if not t:
            continue
        low = t.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(t)
        if len(out) >= cap:
            break
    return out


def _append_unique(terms: list[str], new_terms: list[str], *, cap: int) -> None:
    seen = {t.lower() for t in terms}
    for raw in new_terms:
        t = str(raw).strip()
        if not t or t.lower() in seen:
            continue
        seen.add(t.lower())
        terms.append(t)
        if len(terms) >= cap:
            return


def _terms_from_tags(
    tags: list[Tag],
    *,
    cap: int,
    use_single_word_labels: bool = True,
) -> list[str]:
    """Prefer explicit ``search_terms``; avoid multi-word tag labels (prose)."""

    collected: list[str] = []
    for tag in tags:
        for term in tag.get("search_terms") or []:
            collected.append(str(term).strip())
        if use_single_word_labels:
            label = (tag.get("label") or "").strip()
            if label and len(label.split()) == 1:
                collected.append(label)
        desc = (tag.get("description") or "").strip()
        if desc:
            collected.extend(extract_search_keywords(desc, max_terms=2))
    return _unique_terms(collected, cap=cap)


def build_arxiv_search_query_for_task(
    *,
    anchor_tags: list[Tag],
    angle_tags: list[Tag],
    variant: PromptVariant | None = None,
    user_prompt: str = "",
    max_terms: int = 6,
) -> str:
    """
    Build an arXiv API ``search_query`` unique to this Searcher task.

    All sources contribute candidates; ``compose_arxiv_search_query`` ranks by
    specificity so prompt terms (FLOPs, latency) beat vague tag labels.
    """

    try:
        from maya_papers_mcp.query_keywords import (
            compose_arxiv_search_query_for_task as compose_task_query,
        )
        from maya_papers_mcp.query_keywords import (
            harvest_benchmark_terms,
            harvest_topic_terms,
        )
    except ImportError:
        harvest_benchmark_terms = None  # type: ignore[assignment]
        harvest_topic_terms = None  # type: ignore[assignment,misc]
        compose_task_query = None  # type: ignore[assignment,misc]

    blob = _combined_tag_text(anchor_tags, angle_tags, variant, user_prompt)
    angle_blob = _combined_tag_text([], angle_tags, variant, "")
    candidate_cap = max(max_terms * 3, 12)

    angle_candidates: list[str] = []
    _append_unique(
        angle_candidates,
        _terms_from_tags(angle_tags, cap=max_terms, use_single_word_labels=True),
        cap=candidate_cap,
    )
    if harvest_topic_terms:
        _append_unique(angle_candidates, harvest_topic_terms(angle_blob), cap=candidate_cap)

    background: list[str] = []
    if harvest_topic_terms:
        _append_unique(background, harvest_topic_terms(blob), cap=candidate_cap)
    if harvest_benchmark_terms:
        _append_unique(background, harvest_benchmark_terms(blob), cap=candidate_cap)
    _append_unique(
        background,
        _terms_from_tags(anchor_tags, cap=max_terms, use_single_word_labels=False),
        cap=candidate_cap,
    )
    if user_prompt:
        if harvest_topic_terms:
            _append_unique(background, harvest_topic_terms(user_prompt), cap=candidate_cap)
        _append_unique(
            background,
            extract_search_keywords(user_prompt, max_terms=max_terms),
            cap=candidate_cap,
        )
    if variant:
        variant_text = (variant.get("interpretation_text") or "").strip()
        if harvest_topic_terms:
            _append_unique(background, harvest_topic_terms(variant_text), cap=candidate_cap)

    if compose_task_query is not None:
        return compose_task_query(
            angle_terms=angle_candidates,
            background_terms=background,
        )

    if not angle_candidates and not background:
        return "research"
    return " ".join(angle_candidates + background)
