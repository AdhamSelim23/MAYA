"""
Grader agent — filter candidates by title then abstract relevance.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage

from maya.config import (
    get_grader_abstract_chars,
    get_grader_batch_size,
    get_grader_mode,
)
from maya.llm_budget import is_context_length_error, json_dumps_compact
from maya.safe_errors import report
from maya.teams.research.agents._llm_json import (
    invoke_json_with_retry,
    make_chat_model,
    usage_patch,
)
from maya.teams.research.grader_policy import (
    GraderMode,
    build_graded_paper,
    build_grader_payload,
    build_grader_system_message,
    default_rq_facets,
    enforce_balanced_grader_rules,
    infer_rq_type,
    missing_id_outcome,
    normalize_rq_facets,
    score_first_precheck,
    try_provenance_upgrade,
)
from maya.teams.research.progress_hooks import emit_grader_batch
from maya.teams.research.schemas.types import (
    GradedPaper,
    PaperCandidate,
    PromptVariant,
    RelevanceForm,
    RqFacet,
    Team1State,
)

logger = logging.getLogger(__name__)

# Stable sentinels so degraded (non-LLM) decisions can be counted in the report.
GRADER_JSON_FALLBACK_REASON = "Auto-kept: grader JSON error"
GRADER_NO_DECISIONS_REASON = "Auto-kept: grader did not return valid decisions"


def _grader_batch_size() -> int:
    return get_grader_batch_size()


def _grading_payload(
    *,
    user_prompt: str,
    variants: list[PromptVariant],
    candidates: list[PaperCandidate],
    relevance_form: RelevanceForm | None,
    rq_facets: list[RqFacet],
    rq_type: str,
    grader_mode: GraderMode,
) -> str:
    return json_dumps_compact(
        build_grader_payload(
            user_prompt=user_prompt,
            variants=variants,
            candidates=candidates,
            relevance_form=relevance_form,
            rq_facets=rq_facets,
            rq_type=rq_type,
            grader_mode=grader_mode,
            abstract_cap=get_grader_abstract_chars(),
        )
    )


def grade_candidates(
    user_prompt: str,
    selected_variants: list[PromptVariant],
    candidates: list[PaperCandidate],
    *,
    relevance_form: RelevanceForm | None = None,
    rq_facets: list[RqFacet] | None = None,
    rq_type: str | None = None,
    grader_mode: GraderMode | None = None,
    model=None,
    on_batch_complete: Callable[[dict[str, Any]], None] | None = None,
    worker_index: int = 0,
    worker_task_id: str = "grader_0",
    grader_count: int = 1,
) -> tuple[list[GradedPaper], list[GradedPaper], list]:
    """
    Return (graded_kept, rejected, usage_events).
    """

    if not candidates:
        return [], [], []

    mode: GraderMode = grader_mode or get_grader_mode()  # type: ignore[assignment]
    facets = rq_facets or default_rq_facets()
    rq = rq_type or infer_rq_type(user_prompt)
    system = build_grader_system_message(mode=mode, rq_type=rq)

    batch_size = _grader_batch_size()
    llm = model or make_chat_model()
    all_usage: list = []
    kept: list[GradedPaper] = []
    rejected: list[GradedPaper] = []
    batch_total = (len(candidates) + batch_size - 1) // batch_size

    for batch_index, start in enumerate(range(0, len(candidates), batch_size), start=1):
        to_grade = candidates[start : start + batch_size]
        batch_kept, batch_rejected, usage_events = _grade_batch_with_split(
            llm,
            system,
            user_prompt=user_prompt,
            selected_variants=selected_variants,
            to_grade=to_grade,
            relevance_form=relevance_form,
            rq_facets=facets,
            rq_type=rq,
            grader_mode=mode,
        )
        all_usage.extend(usage_events)
        kept.extend(batch_kept)
        rejected.extend(batch_rejected)

        batch_info = {
            "worker_index": worker_index,
            "worker_task_id": worker_task_id,
            "grader_count": grader_count,
            "batch_index": batch_index,
            "batch_total": batch_total,
            "papers_in_batch": len(to_grade),
            "kept_so_far": len(kept),
            "rejected_so_far": len(rejected),
        }
        if on_batch_complete is not None:
            on_batch_complete(batch_info)
        emit_grader_batch(batch_info)

    return kept, rejected, all_usage


def _resolve_candidate_id(
    raw_id: str,
    by_id: dict[str, PaperCandidate],
) -> str | None:
    """Map LLM ``candidate_id`` to an input id (exact, suffix, or title hint)."""

    cid = (raw_id or "").strip()
    if not cid:
        return None
    if cid in by_id:
        return cid
    for key in by_id:
        if key.endswith(cid) or cid.endswith(key):
            return key
    low = cid.lower()
    for key, cand in by_id.items():
        title = (cand.get("title") or "").lower()
        if len(low) >= 8 and (low in title or title[:48] in low):
            return key
    return None


def _grade_batch_with_split(
    llm,
    system,
    *,
    user_prompt: str,
    selected_variants: list[PromptVariant],
    to_grade: list[PaperCandidate],
    relevance_form: RelevanceForm | None,
    rq_facets: list[RqFacet],
    rq_type: str,
    grader_mode: GraderMode,
) -> tuple[list[GradedPaper], list[GradedPaper], list]:
    """Grade one batch; split in half and retry on context-limit errors."""

    pre_kept: list[GradedPaper] = []
    llm_batch: list[PaperCandidate] = []
    for candidate in to_grade:
        pre = score_first_precheck(candidate, mode=grader_mode)
        if pre is not None:
            pre_kept.append(pre)
        else:
            llm_batch.append(candidate)

    if not llm_batch:
        return pre_kept, [], []

    try:
        data, usage_events = invoke_json_with_retry(
            llm,
            [
                system,
                HumanMessage(
                    content=_grading_payload(
                        user_prompt=user_prompt,
                        variants=selected_variants,
                        candidates=llm_batch,
                        relevance_form=relevance_form,
                        rq_facets=rq_facets,
                        rq_type=rq_type,
                        grader_mode=grader_mode,
                    )
                ),
            ],
            agent_id="grader",
        )
        kept, rejected = _apply_grader_decisions(
            llm_batch,
            data,
            grader_mode=grader_mode,
            rq_facets=rq_facets,
            pre_kept=pre_kept,
        )
        return kept, rejected, usage_events
    except ValueError as exc:
        kept, rejected = _grader_fallback_on_parse_error(
            to_grade, report("grader reply unusable", exc)
        )
        return kept, rejected, []
    except Exception as exc:
        if is_context_length_error(exc) and len(to_grade) > 1:
            mid = len(to_grade) // 2
            k1, r1, u1 = _grade_batch_with_split(
                llm,
                system,
                user_prompt=user_prompt,
                selected_variants=selected_variants,
                to_grade=to_grade[:mid],
                relevance_form=relevance_form,
                rq_facets=rq_facets,
                rq_type=rq_type,
                grader_mode=grader_mode,
            )
            k2, r2, u2 = _grade_batch_with_split(
                llm,
                system,
                user_prompt=user_prompt,
                selected_variants=selected_variants,
                to_grade=to_grade[mid:],
                relevance_form=relevance_form,
                rq_facets=rq_facets,
                rq_type=rq_type,
                grader_mode=grader_mode,
            )
            return k1 + k2, r1 + r2, u1 + u2
        if is_context_length_error(exc):
            kept, rejected = _grader_fallback_on_parse_error(
                to_grade, report("grader reply unusable", exc)
            )
            return kept, rejected, []
        raise


def _grader_fallback_on_parse_error(
    to_grade: list[PaperCandidate],
    error: str,
) -> tuple[list[GradedPaper], list[GradedPaper]]:
    """Keep a batch when the grader LLM returns unparseable output."""

    logger.warning(
        "Grader JSON fallback: keeping %d paper(s) un-graded (%s)",
        len(to_grade),
        error[:160],
    )
    reason = f"{GRADER_JSON_FALLBACK_REASON} ({error[:160]})"
    return (
        [
            {
                "candidate": candidate,
                "decision": "keep",
                "grader_tier": "peripheral",
                "grader_reason": reason,
                "matched_facets": [],
                "failed_facets": [],
            }
            for candidate in to_grade
        ],
        [],
    )


def _apply_grader_decisions(
    to_grade: list[PaperCandidate],
    data: dict[str, Any],
    *,
    grader_mode: GraderMode,
    rq_facets: list | None = None,
    pre_kept: list[GradedPaper] | None = None,
) -> tuple[list[GradedPaper], list[GradedPaper]]:
    decisions_raw = data.get("decisions")
    if not isinstance(decisions_raw, list):
        raise ValueError("grader response must include decisions list")

    by_id = {c["candidate_id"]: c for c in to_grade}
    seen: set[str] = set()
    kept: list[GradedPaper] = list(pre_kept or [])
    for row in pre_kept or []:
        seen.add(row["candidate"]["candidate_id"])
    rejected: list[GradedPaper] = []

    for item in decisions_raw:
        if not isinstance(item, dict):
            continue
        raw_cid = str(item.get("candidate_id", "")).strip()
        cid = _resolve_candidate_id(raw_cid, by_id)
        if cid is None or cid in seen:
            continue
        seen.add(cid)
        graded = enforce_balanced_grader_rules(
            build_graded_paper(by_id[cid], item),
            rq_facets,
            mode=grader_mode,
        )
        upgraded = try_provenance_upgrade(graded, mode=grader_mode)
        if upgraded is not None:
            kept.append(upgraded)
        elif graded["decision"] == "keep":
            kept.append(graded)
        else:
            rejected.append(graded)

    for cid, cand in by_id.items():
        if cid in seen:
            continue
        missing = missing_id_outcome(cand, mode=grader_mode)
        if missing["decision"] == "keep":
            kept.append(missing)
        else:
            rejected.append(missing)

    if (
        not kept
        and to_grade
        and all(g.get("grader_reason") == "No grading decision returned" for g in rejected)
    ):
        logger.warning(
            "Grader returned no valid decisions; keeping %d paper(s) un-graded",
            len(to_grade),
        )
        return (
            [
                {
                    "candidate": c,
                    "decision": "keep",
                    "grader_tier": "peripheral",
                    "grader_reason": GRADER_NO_DECISIONS_REASON,
                    "matched_facets": [],
                    "failed_facets": [],
                }
                for c in to_grade
            ],
            [],
        )

    return kept, rejected


def run_grader(state: Team1State, *, model=None) -> dict[str, object]:
    """Grader node: grade one shard (parallel) or all candidates (direct tests)."""

    task = state.get("grader_task")
    if task:
        candidates = list(task.get("candidates") or [])
        worker_index = int(task.get("worker_index") or 0)
        worker_task_id = str(task.get("task_id") or f"gt_{worker_index}")
        parallel = True
    else:
        candidates = list(state.get("candidates") or [])
        worker_index = 0
        worker_task_id = "grader_0"
        parallel = bool(state.get("grader_count"))

    user_prompt = (state.get("user_prompt") or "").strip()
    variants = list(state.get("selected_variants") or [])
    grader_count = max(1, int(state.get("grader_count") or 1))
    rq_type = str(state.get("rq_type") or infer_rq_type(user_prompt))
    rq_facets = normalize_rq_facets(state.get("rq_facets"))

    kept, rejected, usage_events = grade_candidates(
        user_prompt,
        variants,
        candidates,
        relevance_form=state.get("relevance_form"),
        rq_facets=rq_facets,
        rq_type=rq_type,
        grader_mode=get_grader_mode(),  # type: ignore[arg-type]
        model=model,
        worker_index=worker_index,
        worker_task_id=worker_task_id,
        grader_count=grader_count,
    )

    result: dict[str, object] = {
        "grader_shard_kept": len(kept),
        "grader_shard_rejected": len(rejected),
        **usage_patch(usage_events),
    }
    if parallel or task:
        result["raw_graded_kept"] = kept
        result["raw_rejected"] = rejected
    else:
        result["graded_kept"] = kept
        result["rejected"] = rejected
    return result
