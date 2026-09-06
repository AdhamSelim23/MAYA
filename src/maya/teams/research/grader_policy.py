"""
Field-agnostic grading policy: facets, provenance, modes, and post-LLM rules.
"""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.messages import SystemMessage

from maya.teams.research.schemas.types import (
    GradedPaper,
    GraderDecision,
    GraderTier,
    PaperCandidate,
    PromptVariant,
    RelevanceForm,
    RqFacet,
)

GraderMode = Literal["strict", "balanced", "open"]

# Score caps when core rubric / RQ facets are not met (applied after LLM scoring).
CORE_CRITERION_WEIGHT_MIN = 0.25
CORE_CRITERION_SCORE_MIN = 0.40
CAP_SCORE_PERIPHERAL_TIER = 0.55
CAP_SCORE_MISSING_TOPIC = 0.45
CAP_SCORE_WEAK_CORE_CRITERIA = 0.40
CAP_SCORE_ANY_CORE_BELOW_MIN = 0.50

_PRIMARY_FACET_IDS = ("topic", "method")
_BACKGROUND_FACET_IDS = frozenset({"context", "background"})
_TOPIC_CRITERION_MARKERS = (
    "topic",
    "construct",
    "domain",
    "method",
    "intervention",
    "technique",
    "population",
    "phenomenon",
)

_REVIEW_MARKERS = (
    "systematic",
    "literature review",
    "scoping review",
    "bibliometric",
    "meta-analysis",
    "survey",
    "mapping review",
)

_RQ_TYPE_MARKERS: dict[str, tuple[str, ...]] = {
    "mapping": (
        "what disciplines",
        "landscape",
        "systematic",
        "literature review",
        "scope of",
        "what are the",
        "mapping",
        "taxonomy",
        "overview of",
    ),
    "causal": (
        "effect of",
        "impact of",
        "does ",
        "improve",
        "influence",
        "causal",
        "efficacy",
    ),
    "methodological": (
        "how is",
        "how are",
        "what techniques",
        "what methods",
        "approach",
        "implementation",
    ),
}


def infer_rq_type(user_prompt: str) -> str:
    """Classify RQ shape for grading bias (field-independent)."""

    text = (user_prompt or "").lower()
    for rq_type, markers in _RQ_TYPE_MARKERS.items():
        if any(marker in text for marker in markers):
            return rq_type
    return "descriptive"


def default_rq_facets() -> list[RqFacet]:
    """Generic facets used when the prompt handler omits them."""

    return [
        {
            "id": "topic",
            "label": "Topic / phenomenon",
            "description": "Core subject matter named in the research question",
        },
        {
            "id": "population",
            "label": "Population / setting",
            "description": "Who, where, or what context the RQ targets",
        },
        {
            "id": "method",
            "label": "Methods / techniques",
            "description": "Methods, tools, or techniques the RQ asks about",
        },
        {
            "id": "context",
            "label": "Context / background",
            "description": "Enabling, foundational, or adjacent work cited in reviews",
        },
    ]


def normalize_rq_facets(raw: Any) -> list[RqFacet]:
    if not isinstance(raw, list) or not raw:
        return default_rq_facets()
    facets: list[RqFacet] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("id") or "").strip()
        if not fid:
            continue
        facets.append(
            {
                "id": fid,
                "label": str(item.get("label") or fid).strip(),
                "description": str(item.get("description") or "").strip(),
            }
        )
    return facets or default_rq_facets()


def candidate_provenance(candidate: PaperCandidate) -> dict[str, Any]:
    """How this paper entered the candidate pool."""

    task_id = str(candidate.get("found_by_task_id") or "")
    source_title = str(candidate.get("deep_search_source_title") or "").strip()
    return {
        "found_by_task_id": task_id,
        "is_deep_search": task_id.startswith("ds_"),
        "is_recall_search": task_id.startswith(("st_recall_", "st_broad_")),
        "deep_search_source_title": source_title[:200] if source_title else "",
        "deep_search_parent_influential": bool(
            candidate.get("deep_search_parent_influential")
        ),
        "deep_search_parent_citation_count": candidate.get(
            "deep_search_parent_citation_count"
        ),
    }


def is_second_pass_candidate(candidate: PaperCandidate) -> bool:
    task_id = str(candidate.get("found_by_task_id") or "")
    return task_id.startswith("ds_")


def is_hub_source_title(title: str) -> bool:
    lower = (title or "").lower()
    return any(marker in lower for marker in _REVIEW_MARKERS)


def _shared_grader_rules() -> str:
    return (
        "- Use the relevance_form criteria and rq_facets as the rubric (not free-form RQ guesswork).\n"
        "- Reject on title alone ONLY when the domain mismatch is unambiguous; otherwise use the abstract.\n"
        "- decision values: \"core\" (direct RQ fit), \"peripheral\" (background/adjacent), "
        "\"reject\" (clearly out of scope).\n"
        "- Include matched_facets and failed_facets (lists of rq_facet ids).\n"
    )


def primary_facet_ids(rq_facets: list[RqFacet] | None) -> list[str]:
    """Topic/method facets used for score capping and strict peripheral checks."""

    ids = [str(f.get("id") or "").strip() for f in (rq_facets or []) if f.get("id")]
    primary = [fid for fid in _PRIMARY_FACET_IDS if fid in ids]
    if primary:
        return primary
    return ids[:1]


def _mode_instructions(mode: GraderMode, rq_type: str) -> str:
    base = _shared_grader_rules()
    if mode == "strict":
        return (
            base
            + "- Mode strict: keep only with clear primary-facet overlap; peripheral when the "
            "abstract partially addresses topic or method; reject otherwise.\n"
        )
    if mode == "balanced":
        return (
            base
            + "- Mode balanced (middle ground): keep core when the paper directly addresses the RQ.\n"
            + "- Keep peripheral when the abstract shows evidence for topic, method, population, "
            "or enabling context — not only when both topic and method match.\n"
            + "- For borderline papers, prefer decision \"peripheral\" over \"reject\"; "
            "let the Scorer and handoff threshold trim weak matches.\n"
            + "- Reject only clear domain mismatches (unrelated field, no plausible link to any facet).\n"
            + "- Reject broad opinion or policy commentary with no link to the RQ facets.\n"
            + "- Do not keep on title keywords alone when the abstract is available.\n"
            + "- Deep-search papers cited by a review/SLR parent may be peripheral when "
            "plausibly adjacent to the RQ.\n"
        )
    return (
        base
        + "- Mode open: keep if the paper plausibly addresses ANY rq_facet; reject only "
        "if it addresses NONE.\n"
        + "- For borderline papers, prefer decision \"peripheral\" over \"reject\".\n"
        + "- Mode open: cast a wide net — peripheral and enabling/context papers are kept "
        "for scoring; only reject obvious domain mismatches.\n"
        + f"- RQ type \"{rq_type}\": bias toward keeping survey/context/method papers when "
        "they support landscape-style questions.\n"
    )


def build_grader_system_message(*, mode: GraderMode, rq_type: str) -> SystemMessage:
    return SystemMessage(
        content=(
            "You are the Grader for academic literature search. "
            "Given the research question facets, relevance rubric, and paper metadata, "
            "respond with JSON only:\n"
            "{\n"
            '  "decisions": [\n'
            "    {\n"
            '      "candidate_id": "...",\n'
            '      "decision": "core" | "peripheral" | "reject",\n'
            '      "grader_reason": "one short sentence citing abstract evidence when not obvious",\n'
            '      "matched_facets": ["facet_id", ...],\n'
            '      "failed_facets": ["facet_id", ...]\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "Rules:\n"
            + _mode_instructions(mode, rq_type)
            + "- Include every candidate_id from the input.\n"
        )
    )


def _slim_relevance_form(form: RelevanceForm | None) -> dict[str, Any]:
    if not form:
        return {}
    return {
        "criteria": [
            {
                "id": c.get("id"),
                "name": c.get("name"),
                "description": (c.get("description") or "")[:300],
                "weight": c.get("weight"),
            }
            for c in (form.get("criteria") or [])
        ],
        "total_score_formula": form.get("total_score_formula", "weighted_sum"),
    }


def build_grader_payload(
    *,
    user_prompt: str,
    variants: list[PromptVariant],
    candidates: list[PaperCandidate],
    relevance_form: RelevanceForm | None,
    rq_facets: list[RqFacet],
    rq_type: str,
    grader_mode: GraderMode,
    abstract_cap: int,
) -> dict[str, Any]:
    papers = []
    for candidate in candidates:
        papers.append(
            {
                "candidate_id": candidate["candidate_id"],
                "title": candidate["title"],
                "abstract": (candidate.get("abstract") or "")[:abstract_cap],
                "provenance": candidate_provenance(candidate),
            }
        )
    return {
        "user_prompt": user_prompt,
        "rq_type": rq_type,
        "rq_facets": rq_facets,
        "grader_mode": grader_mode,
        "relevance_form": _slim_relevance_form(relevance_form),
        "selected_variants": [
            {
                "id": v["id"],
                "label": v.get("label", v["id"]),
                "interpretation_text": (v.get("interpretation_text") or "")[:400],
            }
            for v in variants
        ],
        "papers": papers,
    }


def _parse_tier(decision_raw: str) -> GraderTier:
    value = (decision_raw or "").strip().lower()
    if value == "core":
        return "core"
    if value in ("peripheral", "keep"):
        return "peripheral"
    return "reject"


def _parse_string_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x).strip()]


def enforce_balanced_grader_rules(
    graded: GradedPaper,
    rq_facets: list[RqFacet] | None,
    *,
    mode: GraderMode,
) -> GradedPaper:
    """
    Post-LLM tightening for balanced mode: reject only context-only peripheral keeps.

    Papers with population or other non-background facet matches are kept for scoring.
    Weak topic/method fit is handled by score caps and the handoff threshold, not here.
    """

    if mode != "balanced":
        return graded
    if graded.get("decision") != "keep" or graded.get("grader_tier") != "peripheral":
        return graded

    matched = {str(x).strip() for x in (graded.get("matched_facets") or []) if str(x).strip()}
    if not matched:
        return graded

    only_background = matched.issubset(_BACKGROUND_FACET_IDS)
    if only_background:
        reason = str(graded.get("grader_reason") or "").strip()
        suffix = " [Rejected: balanced mode — context/background only]"
        return {
            **graded,
            "decision": "reject",
            "grader_tier": "reject",
            "grader_reason": (reason + suffix).strip(),
        }

    return graded


def core_criterion_ids(relevance_form: RelevanceForm | None) -> list[str]:
    """Highest-weight rubric criteria treated as core for score capping."""

    criteria = list((relevance_form or {}).get("criteria") or [])
    if not criteria:
        return []
    ranked = sorted(
        criteria,
        key=lambda c: float(c.get("weight") or 0),
        reverse=True,
    )
    core = [
        str(c["id"])
        for c in ranked
        if float(c.get("weight") or 0) >= CORE_CRITERION_WEIGHT_MIN
    ]
    if core:
        return core[:3]
    return [str(ranked[0]["id"])] if ranked else []


def topic_criterion_ids(relevance_form: RelevanceForm | None) -> list[str]:
    """Rubric criteria aligned with the RQ topic/method (by id or name)."""

    ids: list[str] = []
    for criterion in (relevance_form or {}).get("criteria") or []:
        cid = str(criterion.get("id") or "").strip()
        if not cid:
            continue
        blob = f"{cid} {criterion.get('name', '')} {criterion.get('description', '')}".lower()
        if any(marker in blob for marker in _TOPIC_CRITERION_MARKERS):
            ids.append(cid)
    return ids


def cap_relevance_score(
    raw_score: float,
    *,
    criterion_scores: dict[str, float],
    graded: GradedPaper | None,
    relevance_form: RelevanceForm | None,
    rq_facets: list[RqFacet] | None = None,
) -> tuple[float, str | None]:
    """
    Lower scores when grader facets or core rubric criteria are not met.

    Returns (capped_score, optional note to append to scorer rationale).
    """

    cap = _clamp_score(raw_score)
    notes: list[str] = []

    if graded and graded.get("grader_tier") == "peripheral":
        if CAP_SCORE_PERIPHERAL_TIER < cap:
            cap = CAP_SCORE_PERIPHERAL_TIER
            notes.append("peripheral tier")

    failed = {str(x).strip() for x in (graded or {}).get("failed_facets") or [] if str(x).strip()}
    primary = set(primary_facet_ids(rq_facets))
    if "topic" in failed or (primary and primary.issubset(failed)):
        if CAP_SCORE_MISSING_TOPIC < cap:
            cap = CAP_SCORE_MISSING_TOPIC
            notes.append("RQ topic/method facet not met")

    core_ids = core_criterion_ids(relevance_form)
    if core_ids:
        core_values = [_clamp_score(criterion_scores.get(cid, 0.0)) for cid in core_ids]
        if all(v < CORE_CRITERION_SCORE_MIN for v in core_values):
            if CAP_SCORE_WEAK_CORE_CRITERIA < cap:
                cap = CAP_SCORE_WEAK_CORE_CRITERIA
                notes.append("core criteria below threshold")
        elif any(v < CORE_CRITERION_SCORE_MIN for v in core_values):
            if CAP_SCORE_ANY_CORE_BELOW_MIN < cap:
                cap = CAP_SCORE_ANY_CORE_BELOW_MIN
                notes.append("a core criterion below threshold")

    topic_ids = topic_criterion_ids(relevance_form)
    if topic_ids:
        topic_values = [_clamp_score(criterion_scores.get(cid, 0.0)) for cid in topic_ids]
        if topic_values and all(v < CORE_CRITERION_SCORE_MIN for v in topic_values):
            if CAP_SCORE_MISSING_TOPIC < cap:
                cap = CAP_SCORE_MISSING_TOPIC
                notes.append("topic rubric criteria not met")

    if cap < _clamp_score(raw_score) - 1e-6 and notes:
        return cap, "Score capped: " + "; ".join(notes)
    return _clamp_score(raw_score), None


def _clamp_score(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 4)


def build_graded_paper(
    candidate: PaperCandidate,
    item: dict[str, Any],
) -> GradedPaper:
    decision_raw = str(item.get("decision", "reject")).strip().lower()
    tier = _parse_tier(decision_raw)
    decision: GraderDecision = "keep" if tier != "reject" else "reject"
    reason = str(item.get("grader_reason") or "").strip() or tier
    graded: GradedPaper = {
        "candidate": candidate,
        "decision": decision,
        "grader_tier": tier,
        "grader_reason": reason,
        "matched_facets": _parse_string_list(item.get("matched_facets")),
        "failed_facets": _parse_string_list(item.get("failed_facets")),
    }
    return graded


def try_provenance_upgrade(
    graded: GradedPaper,
    *,
    mode: GraderMode,
) -> GradedPaper | None:
    """Upgrade certain rejects to peripheral keep based on provenance."""

    if graded.get("grader_tier") != "reject" and graded.get("decision") != "reject":
        return None

    candidate = graded["candidate"]
    prov = candidate_provenance(candidate)
    if mode not in ("balanced", "open"):
        return None

    if not prov.get("is_deep_search"):
        return None

    source = str(prov.get("deep_search_source_title") or "")
    if mode == "balanced" and not is_hub_source_title(source):
        if not prov.get("deep_search_parent_influential"):
            return None

    upgraded: GradedPaper = {
        **graded,
        "decision": "keep",
        "grader_tier": "peripheral",
        "grader_reason": (
            graded.get("grader_reason", "")
            + " [Upgraded: snowball/deep-search provenance — score-first]"
        ).strip(),
        "matched_facets": list(graded.get("matched_facets") or []) or ["context"],
        "failed_facets": list(graded.get("failed_facets") or []),
    }
    return upgraded


def missing_id_outcome(
    candidate: PaperCandidate,
    *,
    mode: GraderMode,
) -> GradedPaper:
    if mode == "strict":
        return {
            "candidate": candidate,
            "decision": "reject",
            "grader_tier": "reject",
            "grader_reason": "No grading decision returned",
            "matched_facets": [],
            "failed_facets": [],
        }
    reason = (
        "Auto-kept: no grader decision (balanced mode — score later)"
        if mode == "balanced"
        else "Auto-kept: no grader decision (open mode — score later)"
    )
    return {
        "candidate": candidate,
        "decision": "keep",
        "grader_tier": "peripheral",
        "grader_reason": reason,
        "matched_facets": [],
        "failed_facets": [],
    }


def score_first_precheck(
    candidate: PaperCandidate,
    *,
    mode: GraderMode,
) -> GradedPaper | None:
    """Pre-LLM keep for deep-search candidates (open: all; balanced: hub/influential only)."""

    if not is_second_pass_candidate(candidate):
        return None

    if mode == "open":
        return {
            "candidate": candidate,
            "decision": "keep",
            "grader_tier": "peripheral",
            "grader_reason": "Score-first: deep-search candidate kept for scorer (open mode)",
            "matched_facets": ["context"],
            "failed_facets": [],
        }

    if mode == "balanced":
        source = str(candidate.get("deep_search_source_title") or "")
        influential = bool(candidate.get("deep_search_parent_influential"))
        if is_hub_source_title(source) or influential:
            return {
                "candidate": candidate,
                "decision": "keep",
                "grader_tier": "peripheral",
                "grader_reason": (
                    "Score-first: deep-search from review hub kept for scorer (balanced mode)"
                ),
                "matched_facets": ["context"],
                "failed_facets": [],
            }

    return None
