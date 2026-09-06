"""
MCP client for Team 2 (full-text fetch).

Reuses the persistent Team 1 stdio session when the Results server is the same
``MAYA_MCP_COMMAND`` (default). A separate ``MAYA_RESULTS_MCP_COMMAND`` still
opens a short-lived session.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from maya.config import get_mcp_command, get_results_mcp_args, get_results_mcp_command
from maya.teams.research.mcp.client import (
    McpNotConfiguredError,
    _parse_command_line,
    _payload_from_call_result,
    call_tool,
    mcp_subprocess_env,
)


def _results_uses_shared_server() -> bool:
    results_cmd = (get_results_mcp_command() or "").strip()
    base_cmd = (get_mcp_command() or "").strip()
    return bool(base_cmd) and results_cmd == base_cmd


@asynccontextmanager
async def results_mcp_session() -> AsyncIterator[ClientSession]:
    """
    Open a short-lived MCP session for Team 2 tools.

    Yields an initialized ``ClientSession`` ready for ``call_tool``.
    """

    command_line = get_results_mcp_command()
    if not command_line:
        raise McpNotConfiguredError(
            "MCP is not configured. Set MAYA_RESULTS_MCP_COMMAND or MAYA_MCP_COMMAND "
            "to the executable that starts your papers MCP server."
        )

    executable, cmd_args = _parse_command_line(command_line)
    extra_args = get_results_mcp_args()
    server_params = StdioServerParameters(
        command=executable,
        args=cmd_args + extra_args,
        env=mcp_subprocess_env(),
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


async def call_results_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """
    Call one MCP tool on the Results-configured server and return parsed payload.
    """

    if _results_uses_shared_server():
        return await call_tool(tool_name, arguments)

    async with results_mcp_session() as session:
        result = await session.call_tool(
            tool_name,
            arguments,
            read_timeout_seconds=timedelta(seconds=180),
        )
        return _payload_from_call_result(result)
