"""Official MCP SDK client connecting to the employee MCP server via stdio."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parents[2]


class MCPClientError(RuntimeError):
    """Raised when the MCP server cannot be reached or fails protocol execution."""


class EmployeeMCPClient:
    """Client wrapper for discovering and invoking registered MCP tools over stdio."""

    def __init__(
        self,
        settings: Settings | None = None,
        server_module: str | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.server_module = server_module or self.settings.MCP_SERVER_MODULE
        self.extra_env = extra_env or {}

    def _build_server_params(self) -> StdioServerParameters:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(_BACKEND_DIR)
        env.update(self.extra_env)
        return StdioServerParameters(
            command=sys.executable,
            args=["-m", self.server_module],
            env=env,
            cwd=str(_BACKEND_DIR),
        )

    async def alist_tools(self) -> list[dict[str, Any]]:
        """Discover registered tools from the MCP server over stdio."""
        params = self._build_server_params()
        try:
            async with asyncio.timeout(self.settings.MCP_REQUEST_TIMEOUT_SECONDS):
                async with stdio_client(params) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        result = await session.list_tools()
                        return [
                            {
                                "name": tool.name,
                                "description": tool.description or "",
                                "input_schema": tool.inputSchema,
                            }
                            for tool in result.tools
                        ]
        except Exception as exc:
            logger.error("MCP tool discovery failed: %s", type(exc).__name__)
            raise MCPClientError(
                "Unable to connect to the employee data MCP server."
            ) from exc

    async def acall_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Invoke a registered MCP tool over stdio and parse its structured JSON result."""
        params = self._build_server_params()
        try:
            async with asyncio.timeout(self.settings.MCP_REQUEST_TIMEOUT_SECONDS):
                async with stdio_client(params) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        result = await session.call_tool(tool_name, arguments)
                        if result.isError:
                            raise MCPClientError(
                                f"MCP tool '{tool_name}' reported an execution error."
                            )
                        text_parts = [
                            block.text
                            for block in result.content
                            if hasattr(block, "text")
                        ]
                        raw_text = "\n".join(text_parts).strip()
                        if not raw_text:
                            raise MCPClientError(
                                f"MCP tool '{tool_name}' returned an empty response."
                            )
                        parsed = json.loads(raw_text)
                        if not isinstance(parsed, dict):
                            raise MCPClientError(
                                f"MCP tool '{tool_name}' returned an unexpected payload type."
                            )
                        return parsed
        except MCPClientError:
            raise
        except Exception as exc:
            logger.error("MCP tool invocation failed (%s): %s", tool_name, type(exc).__name__)
            raise MCPClientError(
                f"Employee data service is temporarily unavailable while calling '{tool_name}'."
            ) from exc

    def list_tools(self) -> list[dict[str, Any]]:
        """Synchronous helper to discover registered MCP tools."""
        return asyncio.run(self.alist_tools())

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Synchronous helper to invoke a registered MCP tool."""
        return asyncio.run(self.acall_tool(tool_name, arguments))


_mcp_client: EmployeeMCPClient | None = None


def get_mcp_client() -> EmployeeMCPClient:
    """Return the shared EmployeeMCPClient instance."""
    global _mcp_client
    if _mcp_client is None:
        _mcp_client = EmployeeMCPClient()
    return _mcp_client
