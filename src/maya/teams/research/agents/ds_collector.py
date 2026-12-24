"""
DS Collector — gather references from accepted papers for deep search.

After the initial grade/score pass, collects cited references from each accepted
paper and plans Searcher tasks so the pipeline can grade and score them too.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from langgraph.types import Overwrite
from maya_papers_mcp.runtime_env import getenv, override_env

from maya.conductor.credential_context import papers_client_context
from maya.conductor.research_settings import get_deep_search_refs_per_paper
from maya.config import (
    get_deep_search_max_parents,
    get_deep_search_max_tasks,
    get_deep_search_ref_search_limit,
    get_mcp_tool_search,
)
from maya.teams.research.mcp.search import build_mcp_args_for_search
from maya.teams.research.references.semantic_scholar_refs import fetch_references
from maya.teams.research.schemas.types import (
    RqFacet,
    ScoredPaper,
    SearchTask,
    Tag,
    Team1State,
)
from maya.teams.research.search_keywords import extract_search_keywords
from maya.teams.research.text_markup import strip_title_markup

logger = logging.getLogger(__name__)

# Deep-search references come only from Semantic Scholar. Without an API key the
# shared keyless pool returns 429 constantly; with the default 5 retries and
# 20s→80s escalating cooldowns a single parent can block for ~200s, so 5 parents
# can freeze the searchers page for ~16 minutes. When no key is configured, cap
# retries/cooldown so a rate-limited parent fails fast and is skipped — the run
# then proceeds to paper selection instead of hanging.
_KEYLESS_DEEP_SEARCH_S2_ENV = {
    "SEMANTIC_SCHOLAR_MAX_RETRIES": "2",
    "SEMANTIC_SCHOLAR_429_COOLDOWN_SEC": "5",
    "SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC": "1",
    "HTTP_TIMEOUT_SEC": "15",
}


@contextmanager
def _bounded_s2_env_when_keyless() -> Iterator[None]:
    """
    Provider settings for reference lookups made from this process.

    Uses the active run's keys, and caps Semantic Scholar retries/cooldown when there
    is no key. Bound to this thread: the environment is shared with other visitors.
    """

    with papers_client_context():
        if (getenv("SEMANTIC_SCHOLAR_API_KEY") or "").strip():
            yield
            return
        with override_env(_KEYLESS_DEEP_SEARCH_S2_ENV):
            yield


_REVIEW_MARKERS = (
    "systematic",
    "literature review",
    "scoping review",
    "bibliometric",
    "meta-analysis",
    "systematic review",
)


def _derive_topic_terms(
    user_prompt: str,
    tags: list[Tag] | None,
    rq_facets: list[RqFacet] | None = None,
) -> tuple[str, ...]:
    """
    Topic keywords derived from the prompt's tags, facets, and text.

    Replaces hardcoded domain words so deep-search reference filtering is
    field-agnostic (works for cybersecurity, software engineering, etc.).
    """

    terms: list[str] = []
    seen: set[str] = set()

    def _add(value: Any) -> None:
        cleaned = " ".join(str(value or "").lower().split())
        if len(cleaned) < 4 or cleaned in seen:
            return
        seen.add(cleaned)
        terms.append(cleaned)

    for tag in tags or []:
        for term in tag.get("search_terms") or []:
            _add(term)
        _add(tag.get("label"))
    for facet in rq_facets or []:
        _add(facet.get("label"))
    for keyword in extract_search_keywords(user_prompt or "", max_terms=8):
        _add(keyword)
    return tuple(terms)


def _normalize_title(title: str) -> str:
    return " ".join(title.lower().split())


def _known_titles(scored: list[ScoredPaper]) -> set[str]:
    return {_normalize_title(p["candidate"]["title"]) for p in scored if p.get("candidate")}


def _known_candidate_ids(scored: list[ScoredPaper]) -> set[str]:
    return {p["candidate"]["candidate_id"] for p in scored if p.get("candidate")}


def _reference_query(ref: dict[str, Any]) -> str:
    title = str(ref.get("title") or "").strip()
    authors = ref.get("authors") or []
    if authors:
        first = str(authors[0]).strip()
        if first:
            return f"{title} {first}"
    return title


def _is_hub_paper(paper: ScoredPaper) -> bool:
    candidate = paper.get("candidate") or {}
    title = (candidate.get("title") or "").lower()
    return any(marker in title for marker in _REVIEW_MARKERS)


def _hub_score(paper: ScoredPaper) -> int:
    candidate = paper.get("candidate") or {}
    title = (candidate.get("title") or "").lower()
    score = int(float(paper.get("relevance_score") or 0) * 100)
    if any(marker in title for marker in _REVIEW_MARKERS):
        score += 50
    return score


def _ref_relevant_for_deep_search(
    ref: dict[str, Any],
    user_prompt: str,
    topic_terms: tuple[str, ...] = (),
) -> bool:
    title = (ref.get("title") or "").lower()
    if not title:
        return False
    if any(term in title for term in topic_terms):
        return True
    if ref.get("is_influential"):
        return True
    count = ref.get("in_paper_citation_count")
    if isinstance(count, int) and count >= 2:
        return True
    if user_prompt:
        for kw in user_prompt.lower().split():
            if len(kw) >= 5 and kw in title:
                return True
    return False


def _ref_priority(ref: dict[str, Any]) -> int:
    priority = 0
    if ref.get("is_influential"):
        priority += 100
    count = ref.get("in_paper_citation_count")
    if isinstance(count, int):
        priority += count * 10
    return priority


def _is_semantic_scholar_rate_limit(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        message = str(exc).lower()
        return "429" in message or "rate limit" in message
    if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
        return exc.response.status_code == 429
    message = str(exc).lower()
    return "429" in message and "semantic scholar" in message


def _select_hub_parents(
    scored: list[ScoredPaper],
    *,
    max_parents: int,
) -> list[ScoredPaper]:
    ranked = sorted(scored, key=_hub_score, reverse=True)
    hubs = [paper for paper in ranked if _is_hub_paper(paper)]
    if hubs:
        return hubs[:max_parents]
    return ranked[:max_parents]


def _build_reference_search_task(
    ref: dict[str, Any],
    *,
    task_index: int,
    source_title: str,
    source_candidate_id: str,
    tag_ids: list[str],
    limit: int,
) -> SearchTask:
    query = _reference_query(ref)
    mcp_tool = get_mcp_tool_search()
    goal = f"Deep search: resolve reference cited by “{source_title[:80]}”"
    task_id = f"ds_{task_index}"
    task: SearchTask = {
        "task_id": task_id,
        "tag_ids": tag_ids,
        "query": query,
        "limit": limit,
        "mcp_tool": mcp_tool,
        "mcp_args": build_mcp_args_for_search(query, tag_ids, limit),
        "goal": goal,
        "variant_label": "Deep search",
        "tag_labels": [],
        "search_strategy": "deep",
        "deep_search_source_title": strip_title_markup(source_title),
        "deep_search_source_candidate_id": source_candidate_id,
    }
    count = ref.get("in_paper_citation_count")
    if isinstance(count, int):
        task["deep_search_parent_citation_count"] = count
    if ref.get("is_influential"):
        task["deep_search_parent_influential"] = True
    return task


def collect_reference_search_tasks(
    scored: list[ScoredPaper],
    *,
    refs_per_paper: int,
    tag_ids: list[str],
    user_prompt: str = "",
    topic_terms: tuple[str, ...] | None = None,
    search_limit: int | None = None,
    max_tasks: int | None = None,
    max_parents: int | None = None,
) -> list[SearchTask]:
    """Build Searcher tasks for references not already in the accepted set."""

    if not scored:
        return []

    terms = topic_terms if topic_terms is not None else _derive_topic_terms(user_prompt, None)

    limit = search_limit if search_limit is not None else get_deep_search_ref_search_limit()
    task_cap = max_tasks if max_tasks is not None else get_deep_search_max_tasks()
    parent_cap = max_parents if max_parents is not None else get_deep_search_max_parents()

    known_titles = _known_titles(scored)
    known_ids = _known_candidate_ids(scored)
    tasks: list[SearchTask] = []
    seen_ref_titles: set[str] = set()
    processed_parents: set[str] = set()
    task_index = 0

    hub_parents = _select_hub_parents(scored, max_parents=parent_cap)

    for paper in hub_parents:
        if task_index >= task_cap:
            break
        candidate = paper.get("candidate")
        if not candidate:
            continue
        parent_id = (candidate.get("candidate_id") or "").strip()
        if parent_id and parent_id in processed_parents:
            continue
        if parent_id:
            processed_parents.add(parent_id)
        try:
            refs = fetch_references(
                candidate,
                limit=max(refs_per_paper * 3, refs_per_paper),
                max_pages=2,
            )
        except (TimeoutError, httpx.HTTPStatusError, httpx.HTTPError) as exc:
            if _is_semantic_scholar_rate_limit(exc):
                logger.warning(
                    "Semantic Scholar rate limited while fetching refs for %s; skipping parent",
                    parent_id or candidate.get("title", "")[:60],
                )
                continue
            raise
        filtered_refs = [
            ref for ref in refs if _ref_relevant_for_deep_search(ref, user_prompt, terms)
        ]
        sorted_refs = sorted(filtered_refs, key=_ref_priority, reverse=True)
        parent_tasks = 0
        for ref in sorted_refs:
            if task_index >= task_cap or parent_tasks >= refs_per_paper:
                break
            norm = _normalize_title(ref.get("title") or "")
            if not norm or norm in known_titles or norm in seen_ref_titles:
                continue
            doi = (ref.get("doi") or "").strip()
            if doi and doi in known_ids:
                continue
            seen_ref_titles.add(norm)
            tasks.append(
                _build_reference_search_task(
                    ref,
                    task_index=task_index,
                    source_title=candidate.get("title") or "",
                    source_candidate_id=parent_id,
                    tag_ids=tag_ids,
                    limit=limit,
                )
            )
            task_index += 1
            parent_tasks += 1

    return tasks


def run_ds_collector_plan(state: Team1State) -> dict[str, object]:
    """
    Plan deep-search reference lookups after the initial scoring pass.

    When references are found, snapshots prior results and resets round
    accumulators so Searchers can run again on the new tasks.
    """

    if not state.get("deep_search_enabled"):
        return {"deep_search_completed": True}

    if state.get("deep_search_completed"):
        return {}

    scored = list(state.get("scored") or [])
    if not scored:
        return {"deep_search_completed": True}

    refs_per_paper = int(
        state.get("deep_search_refs_per_paper") or get_deep_search_refs_per_paper()
    )
    tags = list(state.get("tags") or [])
    tag_ids = [t["id"] for t in tags[:1]]
    user_prompt = str(state.get("user_prompt") or "")
    topic_terms = _derive_topic_terms(user_prompt, tags, state.get("rq_facets"))
    with _bounded_s2_env_when_keyless():
        search_tasks = collect_reference_search_tasks(
            scored,
            refs_per_paper=refs_per_paper,
            tag_ids=tag_ids,
            user_prompt=user_prompt,
            topic_terms=topic_terms,
        )

    if not search_tasks:
        return {"deep_search_completed": True}

    update: dict[str, Any] = {
        "deep_search_round": True,
        "prior_scored": scored,
        "prior_graded_kept": list(state.get("graded_kept") or []),
        "prior_rejected": list(state.get("rejected") or []),
        "search_tasks": search_tasks,
        "searcher_count": len(search_tasks),
        "candidates": [],
        "graded_kept": [],
        "rejected": [],
        "scored": [],
        "grade_tasks": [],
        "score_tasks": [],
        "raw_candidates": Overwrite([]),
        "raw_graded_kept": Overwrite([]),
        "raw_rejected": Overwrite([]),
        "raw_scored": Overwrite([]),
        "failed_tasks": Overwrite([]),
        "search_diagnostics": Overwrite([]),
    }
    return update
