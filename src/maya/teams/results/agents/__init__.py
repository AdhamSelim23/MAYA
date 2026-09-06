"""Team 2 agent nodes."""

from maya.teams.results.agents.apply_g3 import run_apply_g3_selection
from maya.teams.results.agents.draft_generator import (
    build_results_report,
    run_draft_generator,
)
from maya.teams.results.agents.merge_analyses import run_merge_analyses
from maya.teams.results.agents.researcher import analyze_paper, run_researcher
from maya.teams.results.agents.results_manager import (
    build_skipped_results_report,
    run_results_manager_plan,
)
from maya.teams.results.agents.validate_setup import run_validate_setup

__all__ = [
    "analyze_paper",
    "build_results_report",
    "build_skipped_results_report",
    "run_apply_g3_selection",
    "run_draft_generator",
    "run_merge_analyses",
    "run_researcher",
    "run_results_manager_plan",
    "run_validate_setup",
]
