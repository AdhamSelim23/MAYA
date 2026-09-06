"""
Proxy human gates (G1/G2/G3) from Conductor to team CLI collectors.
"""

from __future__ import annotations

from typing import Any

from maya.conductor.schemas.types import ConductorInterrupt, MemoryRecordPreview
from maya.teams.research.cli_io import prompt_yes_no
from maya.teams.research.run import _collect_g1_resume, _collect_g2_resume
from maya.teams.results.run import _collect_g3_resume


def collect_resume_payload(interrupt: ConductorInterrupt) -> dict[str, Any]:
    """
    Interactive resume payload for the current ``pending_interrupt``.

    Forwards the team interrupt ``payload`` unchanged into team collectors.
    """

    kind = interrupt["kind"]
    payload = interrupt["payload"]

    if kind == "g1":
        return dict(_collect_g1_resume(payload))
    if kind == "g2":
        return dict(_collect_g2_resume(payload))
    if kind == "g3":
        return dict(_collect_g3_resume(payload))
    if kind == "g_confirm":
        preview = interrupt.get("payload") or {}
        return collect_g_confirm_resume(preview)  # type: ignore[arg-type]

    raise ValueError(f"cannot collect resume for interrupt kind: {kind}")


def collect_g_confirm_resume(preview: MemoryRecordPreview) -> dict[str, Any]:
    """Interactive G_confirm: save run to memory or decline."""

    will_store = preview.get("will_store") or {}
    print("\n--- Gate G_confirm: save this run to memory? ---\n")
    print(f"Thread: {preview.get('thread_id')}")
    print(f"Run id: {preview.get('run_id')}")
    print(f"Question: {preview.get('user_prompt', '')[:120]}")
    print(f"Research: {will_store.get('research_summary', '?')}")
    print(f"Results: {will_store.get('results_summary', '?')}")
    print(
        f"Records in thread after store: {will_store.get('record_count_after', '?')}"
    )
    print(f"Default storage mode: {preview.get('storage_mode_default', 'compact')}")

    if not prompt_yes_no("Save this run to memory?", default_yes=True):
        return {"confirmed": False}

    use_compact = prompt_yes_no("Use compact storage?", default_yes=True)
    storage_mode = "compact" if use_compact else "full"

    include_research = prompt_yes_no("Include research report?", default_yes=True)
    include_results = prompt_yes_no("Include results report?", default_yes=True)

    if not include_research and not include_results:
        print("At least one report must be included to store.", flush=True)
        return collect_g_confirm_resume(preview)

    return {
        "confirmed": True,
        "storage_mode": storage_mode,
        "include_research_report": include_research,
        "include_results_report": include_results,
    }


def print_interrupt_banner(interrupt: ConductorInterrupt) -> None:
    """Print which team gate is active."""

    team = interrupt["team"]
    kind = interrupt["kind"]
    print(f"\n=== Conductor → {team} gate ({kind}) ===\n")
