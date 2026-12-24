"""Model Context Protocol (MCP) server and client package."""

from app.mcp.client import EmployeeMCPClient, MCPClientError, get_mcp_client

__all__ = ["EmployeeMCPClient", "MCPClientError", "get_mcp_client"]
