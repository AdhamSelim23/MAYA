"""
Scorer agent — score kept papers and fill extraction fields from abstracts.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from maya.config import get_scorer_abstract_chars, get_scorer_batch_size
from maya.llm_budget import is_context_length_error, json_dumps_compact
from maya.safe_errors import report
from maya.teams.research.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
    usage_patch,
)
from maya.teams.research.grader_policy import cap_relevance_score, normalize_rq_facets
from maya.teams.research.progress_hooks import emit_scorer_batch
from maya.teams.research.schemas.types import (
    ExtractionScheme,
    GradedPaper,
    RelevanceForm,
    RqFacet,
    ScoredPaper,
    Tag,
    Team1State,
)

logger = logging.getLogger(__name__)

# Stable sentinel so degraded (non-LLM) scores can be counted in the report.
SCORER_JSON_FALLBACK_RATIONALE = "Auto-scored: scorer JSON error"

SCORER_SYSTEM = SystemMessage(
    content=(
        "You are the Scorer for academic literature search. "
        "Score kept papers using the relevance form rubric and extraction scheme. "
        "Respond with JSON only:\n"
        '{"scores": [{"candidate_id": "...", "criterion_scores": {"c_id": 0.0}, '
        '"tag_ids": ["tag_id"], "extracted": {"field_key": "value or null"}, '
        '"scorer_rationale": "short quote-based note"}]}\n'
        "Rules:\n"
        "- criterion_scores: each criterion 0.0 to 1.0 per scoring_guide.\n"
        "- Each paper includes a grader_assessment (tier, matched_facets, "
        "failed_facets, reason) from an upstream relevance check. Treat it as a "
        "prior: reward matched_facets and be skeptical on failed_facets, but "
        "score from the abstract — do not blindly copy the grader.\n"
        '- A "peripheral" grader_tier signals background/adjacent relevance; '
        'such papers should usually score lower than "core" ones.\n'
        "- tag_ids: subset of provided tag ids that apply.\n"
        "- extracted: one key per extraction scheme field; null if not in abstract.\n"
        "- Do not invent DOI, title, or year.\n"
        "- Include every candidate_id from input."
    )
)


def _clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _weighted_relevance_score(
    criterion_scores: dict[str, float],
    form: RelevanceForm,
) -> float:
    """Compute weighted sum from the relevance form (each criterion in [0, 1])."""

    total = 0.0
    for criterion in form.get("criteria") or []:
        cid = criterion["id"]
        weight = float(criterion.get("weight", 0))
        total += weight * _clamp_unit(criterion_scores.get(cid, 0.0))
    return round(_clamp_unit(total), 4)


def _slim_relevance_form(form: RelevanceForm) -> dict[str, Any]:
    criteria = []
    for c in form.get("criteria") or []:
        criteria.append(
            {
                "id": c["id"],
                "name": c.get("name", c["id"]),
                "weight": c.get("weight", 0),
                "scoring_guide": (c.get("scoring_guide") or "")[:400],
            }
        )
    return {
        "criteria": criteria,
        "total_score_formula": form.get("total_score_formula", "weighted_sum"),
    }


def _slim_extraction_scheme(scheme: ExtractionScheme) -> dict[str, Any]:
    fields = []
    for f in scheme.get("fields") or []:
        fields.append(
            {
                "key": f["key"],
                "label": f.get("label", f["key"]),
                "description": (f.get("description") or "")[:300],
            }
        )
    return {"fields": fields}


def _grader_assessment(graded: GradedPaper) -> dict[str, Any]:
    """Compact grader signal handed to the scorer as a relevance prior."""

    return {
        "tier": graded.get("grader_tier") or "peripheral",
        "matched_facets": list(graded.get("matched_facets") or []),
        "failed_facets": list(graded.get("failed_facets") or []),
        "reason": (str(graded.get("grader_reason") or "")[:240]),
    }


def _scoring_payload(
    graded_kept: list[GradedPaper],
    relevance_form: RelevanceForm,
    tags: list[Tag],
    extraction_scheme: ExtractionScheme,
) -> str:
    """Build user JSON for the scorer."""

    abstract_cap = get_scorer_abstract_chars()
    papers = [
        {
            "candidate_id": g["candidate"]["candidate_id"],
            "title": g["candidate"]["title"],
            "abstract": (g["candidate"].get("abstract") or "")[:abstract_cap],
            "grader_assessment": _grader_assessment(g),
        }
        for g in graded_kept
    ]
    tag_info = [
        {
            "id": t["id"],
            "label": t["label"],
            "description": (t.get("description") or "")[:200],
        }
        for t in tags
    ]
    return json_dumps_compact(
        {
            "papers": papers,
            "relevance_form": _slim_relevance_form(relevance_form),
            "tags": tag_info,
            "extraction_scheme": _slim_extraction_scheme(extraction_scheme),
        }
    )


def score_papers(
    graded_kept: list[GradedPaper],
    relevance_form: RelevanceForm,
    tags: list[Tag],
    extraction_scheme: ExtractionScheme,
    *,
    rq_facets: list[RqFacet] | None = None,
    model=None,
    on_batch_complete: Callable[[dict[str, Any]], None] | None = None,
    worker_index: int = 0,
    worker_task_id: str = "scorer_0",
    scorer_count: int = 1,
) -> tuple[list[ScoredPaper], list]:
    """Score each kept paper; return (scored list, usage_events)."""

    if not graded_kept:
        return [], []

    valid_tag_ids = {t["id"] for t in tags}
    field_keys = [f["key"] for f in extraction_scheme.get("fields", [])]
    batch_size = get_scorer_batch_size()
    llm = model or make_chat_model()
    all_usage: list = []
    scored: list[ScoredPaper] = []
    batch_total = (len(graded_kept) + batch_size - 1) // batch_size

    for batch_index, start in enumerate(range(0, len(graded_kept), batch_size), start=1):
        batch = graded_kept[start : start + batch_size]
        batch_scored, usage_events = _score_batch_with_split(
            llm,
            batch,
            relevance_form=relevance_form,
            tags=tags,
            extraction_scheme=extraction_scheme,
            valid_tag_ids=valid_tag_ids,
            field_keys=field_keys,
            rq_facets=rq_facets,
        )
        all_usage.extend(usage_events)
        scored.extend(batch_scored)

        batch_info = {
            "worker_index": worker_index,
            "worker_task_id": worker_task_id,
            "scorer_count": scorer_count,
            "batch_index": batch_index,
            "batch_total": batch_total,
            "papers_in_batch": len(batch),
            "scored_so_far": len(scored),
        }
        if on_batch_complete is not None:
            on_batch_complete(batch_info)
        emit_scorer_batch(batch_info)

    return scored, all_usage


def _score_batch_with_split(
    llm,
    batch: list[GradedPaper],
    *,
    relevance_form: RelevanceForm,
    tags: list[Tag],
    extraction_scheme: ExtractionScheme,
    valid_tag_ids: set[str],
    field_keys: list[str],
    rq_facets: list[RqFacet] | None = None,
) -> tuple[list[ScoredPaper], list]:
    """Score one batch; split in half and retry on context-limit errors."""

    try:
        data, usage_events = invoke_json_with_retry(
            llm,
            [
                SCORER_SYSTEM,
                HumanMessage(
                    content=_scoring_payload(batch, relevance_form, tags, extraction_scheme)
                ),
            ],
            agent_id="scorer",
        )
        return (
            _apply_scorer_results(
                batch,
                data,
                relevance_form,
                valid_tag_ids,
                field_keys,
                rq_facets=rq_facets,
            ),
            usage_events,
        )
    except ValueError as exc:
        return _scorer_fallback_on_parse_error(batch, report("scorer reply unusable", exc)), []
    except Exception as exc:
        if is_context_length_error(exc) and len(batch) > 1:
            mid = len(batch) // 2
            left, usage_left = _score_batch_with_split(
                llm,
                batch[:mid],
                relevance_form=relevance_form,
                tags=tags,
                extraction_scheme=extraction_scheme,
                valid_tag_ids=valid_tag_ids,
                field_keys=field_keys,
                rq_facets=rq_facets,
            )
            right, usage_right = _score_batch_with_split(
                llm,
                batch[mid:],
                relevance_form=relevance_form,
                tags=tags,
                extraction_scheme=extraction_scheme,
                valid_tag_ids=valid_tag_ids,
                field_keys=field_keys,
                rq_facets=rq_facets,
            )
            return left + right, usage_left + usage_right
        if is_context_length_error(exc):
            return _scorer_fallback_on_parse_error(batch, report("scorer reply unusable", exc)), []
        raise


def _scorer_fallback_on_parse_error(
    batch: list[GradedPaper],
    error: str,
) -> list[ScoredPaper]:
    """Assign neutral scores when the scorer LLM returns unparseable output."""

    logger.warning(
        "Scorer JSON fallback: assigning 0.0 to %d paper(s) (%s)",
        len(batch),
        error[:160],
    )
    reason = f"{SCORER_JSON_FALLBACK_RATIONALE} ({error[:160]})"
    return [
        {
            "candidate": graded["candidate"],
            "relevance_score": 0.0,
            "criterion_scores": {},
            "tag_ids": [],
            "extracted": {},
            "scorer_rationale": reason,
        }
        for graded in batch
    ]


def _apply_scorer_results(
    batch: list[GradedPaper],
    data: dict[str, Any],
    relevance_form: RelevanceForm,
    valid_tag_ids: set[str],
    field_keys: list[str],
    *,
    rq_facets: list[RqFacet] | None = None,
) -> list[ScoredPaper]:
    scores_raw = data.get("scores")
    if not isinstance(scores_raw, list):
        raise ValueError("scorer response must include scores list")

    by_id = {g["candidate"]["candidate_id"]: g for g in batch}
    seen: set[str] = set()
    scored: list[ScoredPaper] = []

    for item in scores_raw:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("candidate_id", "")).strip()
        if cid not in by_id or cid in seen:
            continue
        seen.add(cid)

        crit_raw = item.get("criterion_scores") or {}
        if not isinstance(crit_raw, dict):
            crit_raw = {}
        criterion_scores = {
            str(k): _clamp_unit(v) for k, v in crit_raw.items() if isinstance(v, (int, float))
        }

        tag_ids_raw = item.get("tag_ids") or []
        tag_ids = [str(t) for t in tag_ids_raw if str(t) in valid_tag_ids]

        extracted_raw = item.get("extracted") or {}
        extracted: dict[str, Any] = {key: None for key in field_keys}
        if isinstance(extracted_raw, dict):
            for key in field_keys:
                if key in extracted_raw:
                    extracted[key] = extracted_raw[key]

        raw_score = _weighted_relevance_score(criterion_scores, relevance_form)
        relevance_score, cap_note = cap_relevance_score(
            raw_score,
            criterion_scores=criterion_scores,
            graded=by_id[cid],
            relevance_form=relevance_form,
            rq_facets=rq_facets,
        )
        rationale = str(item.get("scorer_rationale", "")).strip()
        if cap_note:
            rationale = f"{rationale} [{cap_note}]".strip() if rationale else cap_note

        scored.append(
            {
                "candidate": by_id[cid]["candidate"],
                "relevance_score": relevance_score,
                "criterion_scores": criterion_scores,
                "tag_ids": tag_ids,
                "extracted": extracted,
                "scorer_rationale": rationale,
            }
        )

    return scored


def run_scorer(state: Team1State, *, model=None) -> dict[str, object]:
    """Scorer node: score one shard (parallel) or all kept papers (direct tests)."""

    task = state.get("scorer_task")
    relevance_form = state.get("relevance_form")
    tags = list(state.get("tags") or [])
    extraction_scheme = state.get("extraction_scheme")

    if not relevance_form or not extraction_scheme:
        raise ValueError("relevance_form and extraction_scheme required for scorer")

    if task:
        graded_kept = list(task.get("graded_kept") or [])
        worker_index = int(task.get("worker_index") or 0)
        worker_task_id = str(task.get("task_id") or f"st_{worker_index}")
        parallel = True
    else:
        graded_kept = list(state.get("graded_kept") or [])
        worker_index = 0
        worker_task_id = "scorer_0"
        parallel = bool(state.get("scorer_count"))

    if not graded_kept and not task:
        candidates = list(state.get("candidates") or [])
        graded_kept = [
            {
                "candidate": c,
                "decision": "keep",
                "grader_reason": "Scored without grader keep (all were filtered or ungraded)",
            }
            for c in candidates
        ]

    scorer_count = max(1, int(state.get("scorer_count") or 1))
    rq_facets = normalize_rq_facets(state.get("rq_facets"))
    scored, usage_events = score_papers(
        graded_kept,
        relevance_form,
        tags,
        extraction_scheme,
        rq_facets=rq_facets,
        model=model,
        worker_index=worker_index,
        worker_task_id=worker_task_id,
        scorer_count=scorer_count,
    )

    result: dict[str, object] = {
        "scorer_shard_scored": len(scored),
        **usage_patch(usage_events),
    }
    if parallel or task:
        result["raw_scored"] = scored
    else:
        result["scored"] = scored
    return result
