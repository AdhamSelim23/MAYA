"""
MCP client for the academic papers server (stdio transport).

Uses the official ``mcp`` Python SDK. Set ``MAYA_MCP_COMMAND`` before live runs.
Reuses one stdio session per Conductor process to avoid spawning a new MCP
subprocess on every Searcher call (which often exceeded the read timeout).
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, TypeVar

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from maya.config import get_mcp_args, get_mcp_command, get_mcp_read_timeout_sec
from maya.teams.research.mcp.exceptions import flatten_exception

# LangGraph runs Searchers in parallel threads; each must not open stdio MCP at once.
_MCP_CALL_LOCK = threading.Lock()

_LOOP: asyncio.AbstractEventLoop | None = None
_LOOP_LOCK = threading.Lock()
_RESEARCH_LOOP_RUN_LOCK = threading.Lock()
# Captured on the caller thread before hopping onto the research loop.
_RESEARCH_LOOP_CRED_ID: str | None = None

_T = TypeVar("_T")

# Persistent session (kept open across search calls in the same API process).
_stdio_cm: Any = None
_session_cm: Any = None
_persistent_session: ClientSession | None = None
_persistent_session_cred_id: str | None = None


class McpNotConfiguredError(RuntimeError):
    """Raised when ``MAYA_MCP_COMMAND`` is not set."""


def _parse_command_line(command_line: str) -> tuple[str, list[str]]:
    """
    Split a command string into executable + args.

    ASSUMPTION: simple space split; use ``MAYA_MCP_ARGS`` for extra args if the
    command is a single executable path without spaces.
    """

    parts = command_line.strip().split()
    if not parts:
        raise McpNotConfiguredError("MAYA_MCP_COMMAND is empty")
    return parts[0], parts[1:]


def get_research_mcp_loop() -> asyncio.AbstractEventLoop:
    """Shared event loop for sync search wrappers (one loop per Conductor process)."""

    global _LOOP
    with _LOOP_LOCK:
        if _LOOP is None:
            _LOOP = asyncio.new_event_loop()
        return _LOOP


def run_on_research_loop(coro: Coroutine[Any, Any, _T]) -> _T:
    """
    Run a coroutine on the dedicated research MCP loop.

    Serialized across threads so parallel LangGraph nodes do not call
    ``run_until_complete`` on the same loop concurrently. Captures the caller's
    active ``cred_id`` so the MCP subprocess uses that visitor's keys.
    """

    global _RESEARCH_LOOP_CRED_ID
    from maya.conductor.run_credentials import get_active_cred_id

    with _RESEARCH_LOOP_RUN_LOCK:
        previous = _RESEARCH_LOOP_CRED_ID
        _RESEARCH_LOOP_CRED_ID = get_active_cred_id()
        try:
            loop = get_research_mcp_loop()
            return loop.run_until_complete(coro)
        finally:
            _RESEARCH_LOOP_CRED_ID = previous


def mcp_subprocess_env() -> dict[str, str]:
    """
    Environment for the spawned MCP subprocess.

    Starts from the MCP SDK default env, merges non-secret parent env, then
    overlays the active per-run MCP settings (visitor Unpaywall / provider keys)
    so concurrent users do not inherit each other's secrets from ``os.environ``.
    """

    try:
        from mcp.client.stdio import get_default_environment

        env = dict(get_default_environment())
    except Exception:
        env = {}

    # Inherit PATH and non-credential Maya config from the parent process.
    skip = {
        "OPENAI_API_KEY",
        "UNPAYWALL_EMAIL",
        "SEMANTIC_SCHOLAR_API_KEY",
        "OPENALEX_API_KEY",
        "OPENALEX_MAILTO",
        "MAYA_PAPERS_SETTINGS_PATH",
        "MAYA_PAPERS_SEARCH_SOURCES",
    }
    for key, value in os.environ.items():
        if value is None or key in skip:
            continue
        env[key] = value

    try:
        from maya.conductor.mcp_settings import mcp_settings_env_overlay
        from maya.conductor.run_credentials import get_active_cred_id, get_bundle

        cred_id = (
            _RESEARCH_LOOP_CRED_ID if _RESEARCH_LOOP_CRED_ID is not None else get_active_cred_id()
        )
        bundle = get_bundle(cred_id)
        if bundle and bundle.mcp_settings:
            env.update(mcp_settings_env_overlay(bundle.mcp_settings))
            return env
    except Exception:
        pass

    # Fallback: parent process env (local / non-client mode).
    env.update({k: v for k, v in os.environ.items() if v is not None})
    return env


def _server_params() -> StdioServerParameters:
    command_line = get_mcp_command()
    if not command_line:
        raise McpNotConfiguredError(
            "MAYA_MCP_COMMAND is not set. "
            "Set it to the executable that starts your academic papers MCP server."
        )
    executable, cmd_args = _parse_command_line(command_line)
    return StdioServerParameters(
        command=executable,
        args=cmd_args + get_mcp_args(),
        env=mcp_subprocess_env(),
    )


def _session_broken(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(
        token in text
        for token in (
            "closed",
            "broken pipe",
            "connection",
            "eof",
            "not connected",
            "taskgroup",
        )
    )


async def reset_persistent_mcp_session() -> None:
    """Close the reused MCP session (tests or recovery after transport errors)."""

    global _stdio_cm, _session_cm, _persistent_session, _persistent_session_cred_id
    if _session_cm is not None:
        try:
            await _session_cm.__aexit__(None, None, None)
        except Exception:
            pass
    if _stdio_cm is not None:
        try:
            await _stdio_cm.__aexit__(None, None, None)
        except Exception:
            pass
    _stdio_cm = None
    _session_cm = None
    _persistent_session = None
    _persistent_session_cred_id = None


async def _acquire_persistent_session() -> ClientSession:
    global _stdio_cm, _session_cm, _persistent_session, _persistent_session_cred_id

    from maya.conductor.run_credentials import get_active_cred_id

    wanted = _RESEARCH_LOOP_CRED_ID if _RESEARCH_LOOP_CRED_ID is not None else get_active_cred_id()
    if _persistent_session is not None and _persistent_session_cred_id == wanted:
        return _persistent_session

    if _persistent_session is not None:
        await reset_persistent_mcp_session()

    _stdio_cm = stdio_client(_server_params())
    read_stream, write_stream = await _stdio_cm.__aenter__()
    _session_cm = ClientSession(read_stream, write_stream)
    _persistent_session = await _session_cm.__aenter__()
    await _persistent_session.initialize()
    _persistent_session_cred_id = wanted
    return _persistent_session


@asynccontextmanager
async def mcp_session() -> AsyncIterator[ClientSession]:
    """
    Open a short-lived MCP session over stdio.

    Yields an initialized ``ClientSession`` ready for ``call_tool``.
    Prefer ``call_tool`` (persistent session) in production.
    """

    async with stdio_client(_server_params()) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


def _payload_from_call_result(result: Any) -> Any:
    """
    Extract JSON-friendly data from ``CallToolResult``.

    Prefer ``structuredContent``; else parse text content blocks as JSON.
    """

    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured

    if getattr(result, "isError", False):
        texts: list[str] = []
        for block in getattr(result, "content", []) or []:
            text = getattr(block, "text", None)
            if text:
                texts.append(text)
        message = " ".join(texts) or "MCP tool returned an error"
        raise RuntimeError(message)

    chunks: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            chunks.append(text)
    if not chunks:
        return []

    combined = "".join(chunks).strip()
    if not combined:
        return []
    try:
        return json.loads(combined)
    except json.JSONDecodeError:
        return combined


async def call_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """
    Call one MCP tool and return parsed payload (dict or list).

    Uses a persistent stdio session per process (recreated on transport failure).
    Serialized with ``_MCP_CALL_LOCK`` so parallel Searcher nodes do not
    crash the stdio transport on Windows.
    """

    timeout_sec = get_mcp_read_timeout_sec()
    read_timeout = timedelta(seconds=timeout_sec)

    with _MCP_CALL_LOCK:
        last_exc: BaseException | None = None
        for transport_attempt in range(2):
            try:
                session = await _acquire_persistent_session()
                result = await session.call_tool(
                    tool_name,
                    arguments,
                    read_timeout_seconds=read_timeout,
                )
                return _payload_from_call_result(result)
            except Exception as exc:
                last_exc = exc
                if transport_attempt == 0 and _session_broken(exc):
                    await reset_persistent_mcp_session()
                    continue
                raise RuntimeError(flatten_exception(exc)) from exc
        if last_exc:
            raise RuntimeError(flatten_exception(last_exc)) from last_exc
        raise RuntimeError("MCP call failed")
