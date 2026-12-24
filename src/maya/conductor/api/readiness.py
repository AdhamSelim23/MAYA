"""
Pre-flight checks for Conductor + GUI (LLM, MCP, optional maya-papers package).
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from typing import Any

from maya import config
from maya.conductor.api.site_auth import site_auth_required
from maya.conductor.mcp_settings import get_unpaywall_email


def _mcp_command_issues() -> list[str]:
    cmd = config.get_mcp_command()
    if not cmd:
        return ["MAYA_MCP_COMMAND is not set in .env"]
    lower = cmd.lower()
    if "placeholder" in lower:
        return ["MAYA_MCP_COMMAND still points at a placeholder path"]
    executable = cmd.split()[0]
    if executable in ("python", "python3", "py") and "-m" in cmd:
        module = cmd.split("-m", 1)[1].strip().split()[0]
        if importlib.util.find_spec(module) is None:
            return [
                f"MCP module {module!r} not installed "
                f"(run: pip install -e ./mcp-servers/maya-papers)"
            ]
        return []
    if shutil.which(executable) is None and not os.path.isfile(executable):
        return ["MCP executable not found — check MAYA_MCP_COMMAND"]
    return []


def get_readiness() -> dict:
    """
    Return readiness summary for ``GET /api/conductor/readiness``.

    ``ready`` is True when the system can start a full GUI run (LLM + MCP).
    """

    issues: list[str] = []
    warnings: list[str] = []
    client_only = config.client_credentials_only()

    model = config.get_openai_model_name()
    base_url = config.get_openai_base_url()
    if not model:
        issues.append("OPENAI_MODEL is not set")

    llm_summary = _llm_settings_summary()
    llm_base_url = str(llm_summary.get("base_url") or base_url or "").strip()
    llm_key_set = bool(llm_summary.get("api_key_set")) or config.get_openai_api_key() is not None
    if not client_only:
        if not llm_base_url and not llm_key_set:
            issues.append("OpenAI API key is not set — add yours in Settings → Language model")
        model_ready = bool(model) and (llm_base_url != "" or llm_key_set)
    else:
        model_ready = False

    email = get_unpaywall_email()
    email_ready = bool(email and "@" in email)
    if not client_only:
        if not email_ready:
            issues.append(
                "Unpaywall email is not set — add yours in Database settings "
                "(required for full-text PDF access)"
            )
        elif email.lower().startswith("replace") or "example.com" in email.lower():
            warnings.append("Unpaywall email looks like a placeholder — use your real email")
        database_ready = email_ready and not _mcp_command_issues()
    else:
        database_ready = not _mcp_command_issues()

    mcp_issues = _mcp_command_issues()
    issues.extend(mcp_issues)

    if client_only:
        ready = len(mcp_issues) == 0 and bool(model)
    else:
        ready = len(issues) == 0

    mcp_cmd = config.get_mcp_command() or ""
    if "maya_papers_mcp" in mcp_cmd or "maya-papers" in mcp_cmd:
        checks_note = "maya-papers (literature search + Unpaywall full text)"
    else:
        checks_note = "custom MCP server"
        warnings.append("MAYA_MCP_COMMAND is not maya-papers; ensure tools match tools_schema.md")

    from pathlib import Path

    project_root = Path(__file__).resolve().parents[4]
    gui_dist = project_root / "gui-maya" / "dist"
    if not gui_dist.is_dir():
        gui_dist = project_root / "gui-conductor" / "dist"

    return {
        "ready": ready,
        "model_ready": model_ready,
        "database_ready": database_ready,
        "memory_enabled": config.is_memory_enabled(),
        "alpha_build": not config.is_memory_enabled(),
        "client_credentials_only": client_only,
        "team2_enabled": config.is_team2_enabled(),
        "site_auth_required": site_auth_required(),
        "max_papers_selection": config.get_g3_max_paper_selection(),
        "llm_base_url_allowlist": config.get_llm_base_url_allowlist() if client_only else [],
        "alpha_sequential_fulltext": config.alpha_sequential_fulltext(),
        "issues": issues,
        "warnings": warnings,
        "checks": {
            "llm_model": model,
            "llm_base_url": base_url or "(default OpenAI)",
            "mcp_command_set": bool(mcp_cmd),
            "mcp_stack": checks_note,
            "unpaywall_email_set": False if client_only else email_ready,
            "gui_dist_built": gui_dist.is_dir(),
            "gui_dev_url": "http://localhost:5175",
            "api_url": "http://localhost:8002",
        },
        "mcp_settings": _mcp_settings_summary(),
        "llm_settings": _llm_settings_summary(),
    }


def _llm_settings_summary() -> dict[str, Any]:
    try:
        from maya.conductor.llm_settings import settings_for_api

        return settings_for_api()
    except Exception:
        return {"model": config.get_openai_model_name()}


def _mcp_settings_summary() -> dict[str, Any]:
    try:
        from maya.conductor.mcp_settings import settings_for_api

        return settings_for_api()
    except Exception:
        return {"enabled_sources": ["arxiv"]}
