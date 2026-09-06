"""
LLM token usage tracking for Maya agents.

Extracts counts from LangChain AIMessage metadata and aggregates per agent / run.
"""

from __future__ import annotations

from typing import Any, Literal

from typing_extensions import TypedDict

TeamId = Literal["team1", "team2"]


class TokenUsageEvent(TypedDict, total=False):
    """One LLM completion (retries count as separate events)."""

    agent_id: str
    team: TeamId
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool


class AgentTokenUsage(TypedDict, total=False):
    """Aggregated usage for one agent (e.g. multiple researcher fan-out calls)."""

    agent_id: str
    team: TeamId
    input_tokens: int
    output_tokens: int
    total_tokens: int
    calls: int
    api_calls: int
    estimated_calls: int


class TokenUsageSummary(TypedDict, total=False):
    """Run-level token totals exposed to Conductor API / UI."""

    by_agent: list[AgentTokenUsage]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    calls: int
    estimated_calls: int


def format_agent_token_source(row: AgentTokenUsage | dict[str, Any]) -> str:
    """Human-readable label: API-reported vs character-estimated token counts."""

    calls = _coerce_int(row.get("calls"))
    if calls <= 0:
        return "—"
    api = _coerce_int(row.get("api_calls"))
    est = _coerce_int(row.get("estimated_calls"))
    if api <= 0 and est <= 0:
        return "API"
    if est <= 0:
        return "API"
    if api <= 0:
        return "Est. (chars)"
    return f"Mixed ({api} API, {est} est.)"


def format_run_token_source(summary: TokenUsageSummary | dict[str, Any]) -> str:
    """Source label for run-level totals."""

    calls = _coerce_int(summary.get("calls"))
    if calls <= 0:
        return "—"
    est = _coerce_int(summary.get("estimated_calls"))
    api = calls - est
    if est <= 0:
        return "API"
    if api <= 0:
        return "Est. (chars)"
    return f"Mixed ({api} API, {est} est.)"


def empty_token_usage_summary() -> TokenUsageSummary:
    """Zeroed summary for new runs."""

    return {
        "by_agent": [],
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "calls": 0,
        "estimated_calls": 0,
    }


def _coerce_int(value: Any) -> int:
    if value is None:
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _usage_from_mapping(usage: dict[str, Any]) -> tuple[int, int, int]:
    """Normalize OpenAI / LangChain usage dicts to (input, output, total)."""

    inp = _coerce_int(usage.get("input_tokens") or usage.get("prompt_tokens"))
    out = _coerce_int(
        usage.get("output_tokens") or usage.get("completion_tokens")
    )
    total = _coerce_int(usage.get("total_tokens")) or (inp + out)
    return inp, out, total


def extract_usage_from_message(message: Any) -> tuple[int, int, int]:
    """
    Read token counts from a LangChain AIMessage (or compatible object).

    Supports ``usage_metadata``, ``response_metadata.token_usage`` / ``usage``,
    and common gateway shapes.
    """

    usage_meta = getattr(message, "usage_metadata", None)
    if isinstance(usage_meta, dict) and usage_meta:
        inp, out, total = _usage_from_mapping(usage_meta)
        if total > 0:
            return inp, out, total

    resp_meta = getattr(message, "response_metadata", None)
    if isinstance(resp_meta, dict):
        for key in ("token_usage", "usage"):
            block = resp_meta.get(key)
            if isinstance(block, dict) and block:
                inp, out, total = _usage_from_mapping(block)
                if total > 0:
                    return inp, out, total

    extra = getattr(message, "additional_kwargs", None)
    if isinstance(extra, dict):
        for key in ("usage", "token_usage"):
            block = extra.get(key)
            if isinstance(block, dict) and block:
                inp, out, total = _usage_from_mapping(block)
                if total > 0:
                    return inp, out, total

    direct = getattr(message, "usage", None)
    if isinstance(direct, dict) and direct:
        inp, out, total = _usage_from_mapping(direct)
        if total > 0:
            return inp, out, total

    return 0, 0, 0


def _message_content_chars(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        total = 0
        for block in content:
            if isinstance(block, str):
                total += len(block)
            elif isinstance(block, dict):
                total += len(str(block.get("text") or block.get("content") or ""))
        return total
    return len(str(content or ""))


def estimate_tokens_from_exchange(
    prompt_messages: list[Any] | None,
    reply: Any,
) -> tuple[int, int, int]:
    """
    Rough token estimate (~4 chars per token) when the gateway omits usage.

    Counts all prompt messages plus the assistant reply body.
    """

    prompt_chars = 0
    for msg in prompt_messages or []:
        prompt_chars += _message_content_chars(getattr(msg, "content", ""))
    reply_chars = _message_content_chars(getattr(reply, "content", ""))
    inp = max(0, prompt_chars // 4)
    out = max(0, reply_chars // 4)
    if inp == 0 and prompt_chars > 0:
        inp = 1
    if out == 0 and reply_chars > 0:
        out = 1
    return inp, out, inp + out


def estimate_tokens_when_missing() -> bool:
    """When True, fill missing API usage with character-based estimates."""

    import os

    raw = os.environ.get("MAYA_TOKEN_ESTIMATE_WHEN_MISSING", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def make_usage_event(
    agent_id: str,
    team: TeamId,
    message: Any,
    *,
    prompt_messages: list[Any] | None = None,
) -> TokenUsageEvent:
    """Build one usage event from a model reply."""

    inp, out, total = extract_usage_from_message(message)
    estimated = False
    if total <= 0 and estimate_tokens_when_missing() and prompt_messages is not None:
        inp, out, total = estimate_tokens_from_exchange(prompt_messages, message)
        estimated = total > 0

    return {
        "agent_id": agent_id,
        "team": team,
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": total,
        "estimated": estimated,
    }


def state_update_from_events(events: list[TokenUsageEvent]) -> dict[str, list[TokenUsageEvent]]:
    """LangGraph state patch for fan-in via ``operator.add``."""

    return {"token_usage_events": list(events)}


def aggregate_usage_events(
    events: list[TokenUsageEvent] | None,
    *,
    team: TeamId | None = None,
) -> TokenUsageSummary:
    """Roll up raw events into per-agent rows and totals."""

    by_agent_map: dict[tuple[str, TeamId], AgentTokenUsage] = {}
    total_in = 0
    total_out = 0
    total_all = 0
    total_calls = 0
    estimated_calls = 0

    for raw in events or []:
        if not isinstance(raw, dict):
            continue
        agent_id = str(raw.get("agent_id") or "unknown").strip() or "unknown"
        agent_team: TeamId = raw.get("team") or team or "team1"  # type: ignore[assignment]
        if team is not None:
            agent_team = team

        inp = _coerce_int(raw.get("input_tokens"))
        out = _coerce_int(raw.get("output_tokens"))
        tot = _coerce_int(raw.get("total_tokens")) or (inp + out)

        key = (agent_id, agent_team)
        if key not in by_agent_map:
            by_agent_map[key] = {
                "agent_id": agent_id,
                "team": agent_team,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "calls": 0,
                "api_calls": 0,
                "estimated_calls": 0,
            }
        row = by_agent_map[key]
        row["input_tokens"] += inp
        row["output_tokens"] += out
        row["total_tokens"] += tot
        row["calls"] += 1
        if raw.get("estimated"):
            row["estimated_calls"] = _coerce_int(row.get("estimated_calls")) + 1
            estimated_calls += 1
        else:
            row["api_calls"] = _coerce_int(row.get("api_calls")) + 1

        total_in += inp
        total_out += out
        total_all += tot
        total_calls += 1

    by_agent = sorted(
        by_agent_map.values(),
        key=lambda r: (-r["total_tokens"], r["agent_id"]),
    )
    return {
        "by_agent": by_agent,
        "input_tokens": total_in,
        "output_tokens": total_out,
        "total_tokens": total_all,
        "calls": total_calls,
        "estimated_calls": estimated_calls,
    }


def merge_token_usage_summaries(
    left: TokenUsageSummary | None,
    right: TokenUsageSummary | None,
) -> TokenUsageSummary:
    """Combine summaries (e.g. Team 1 + Team 2 on one Conductor run)."""

    if not left and not right:
        return empty_token_usage_summary()
    if not left:
        return dict(right)  # type: ignore[arg-type]
    if not right:
        return dict(left)

    combined: dict[tuple[str, TeamId], AgentTokenUsage] = {}
    for summary in (left, right):
        for row in summary.get("by_agent") or []:
            key = (row["agent_id"], row["team"])
            if key not in combined:
                combined[key] = {
                    "agent_id": row["agent_id"],
                    "team": row["team"],
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "calls": 0,
                    "api_calls": 0,
                    "estimated_calls": 0,
                }
            cur = combined[key]
            cur["input_tokens"] += _coerce_int(row.get("input_tokens"))
            cur["output_tokens"] += _coerce_int(row.get("output_tokens"))
            cur["total_tokens"] += _coerce_int(row.get("total_tokens"))
            cur["calls"] += _coerce_int(row.get("calls"))
            cur["api_calls"] += _coerce_int(row.get("api_calls"))
            cur["estimated_calls"] += _coerce_int(row.get("estimated_calls"))

    by_agent = sorted(
        combined.values(),
        key=lambda r: (-r["total_tokens"], r["agent_id"]),
    )
    return {
        "by_agent": by_agent,
        "input_tokens": _coerce_int(left.get("input_tokens"))
        + _coerce_int(right.get("input_tokens")),
        "output_tokens": _coerce_int(left.get("output_tokens"))
        + _coerce_int(right.get("output_tokens")),
        "total_tokens": _coerce_int(left.get("total_tokens"))
        + _coerce_int(right.get("total_tokens")),
        "calls": _coerce_int(left.get("calls")) + _coerce_int(right.get("calls")),
        "estimated_calls": _coerce_int(left.get("estimated_calls"))
        + _coerce_int(right.get("estimated_calls")),
    }


def token_usage_from_graph_result(
    result: dict[str, Any] | None,
    *,
    team: TeamId,
) -> TokenUsageSummary:
    """Read ``token_usage_events`` from a LangGraph invoke result."""

    if not result:
        return empty_token_usage_summary()
    events = result.get("token_usage_events")
    if not isinstance(events, list):
        return empty_token_usage_summary()
    return aggregate_usage_events(events, team=team)
