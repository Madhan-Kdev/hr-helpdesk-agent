"""LangGraph node invoking registered MCP tools via the official MCP client."""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agents.state import HelpdeskAgentState
from app.mcp.client import EmployeeMCPClient, MCPClientError

logger = logging.getLogger(__name__)


def make_call_mcp_tool_node(
    mcp_client: EmployeeMCPClient,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Create an MCP tool execution node bound to EmployeeMCPClient."""

    def call_mcp_tool(state: HelpdeskAgentState) -> HelpdeskAgentState:
        tool_name = state.get("mcp_tool_name")
        tool_args = state.get("mcp_tool_args") or {}

        if not tool_name:
            return {
                "mcp_tool_result": {},
                "mode": "mcp_unavailable",
                "error": "No valid employee data tool could be selected for this request.",
                "error_stage": "mcp_routing",
            }

        try:
            result = mcp_client.call_tool(tool_name, tool_args)
            return {
                "mcp_tool_result": result,
                "error": None,
                "error_stage": None,
            }
        except MCPClientError as exc:
            logger.error("MCP client error invoking %s: %s", tool_name, type(exc).__name__)
            return {
                "mcp_tool_result": {},
                "mode": "mcp_unavailable",
                "error": "The employee data service (MCP) is currently unavailable. Please try again shortly.",
                "error_stage": "mcp_client",
            }
        except Exception as exc:
            logger.error("Unexpected MCP node failure (%s): %s", tool_name, type(exc).__name__)
            return {
                "mcp_tool_result": {},
                "mode": "error",
                "error": "An unexpected error occurred while retrieving employee data.",
                "error_stage": "mcp_client",
            }

    return call_mcp_tool
