"""MCP server exposing controlled employee-data tools over stdio transport.

Start standalone from ``backend/``:
    python -m app.mcp.server
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.services.employee_service import (
    get_employee_leave_summary_record,
    get_employee_record,
    get_leave_balance_records,
)


def create_mcp_server() -> FastMCP:
    """Create and configure the HR/IT Helpdesk MCP server with registered tools."""
    server = FastMCP(
        name="hr-it-helpdesk-employee-mcp",
        instructions=(
            "Provides read-only, parameterized employee profile and leave balance "
            "lookups. No unrestricted SQL access is exposed."
        ),
    )

    @server.tool(
        name="get_employee",
        description=(
            "Retrieve basic non-sensitive profile details (name, department, "
            "designation, employment status) for a specific employee_id such as 'E102'."
        ),
    )
    def get_employee(employee_id: str) -> str:
        """Look up an employee record by business employee_id."""
        try:
            payload: dict[str, Any] = get_employee_record(employee_id)
        except ValueError as exc:
            payload = {"found": False, "error": True, "validation_error": True, "message": str(exc)}
        return json.dumps(payload)

    @server.tool(
        name="get_leave_balance",
        description=(
            "Retrieve leave balance(s) for a specific employee_id (e.g. 'E102'). "
            "Optionally filter by leave_type such as 'Annual', 'Sick', or 'Casual'."
        ),
    )
    def get_leave_balance(employee_id: str, leave_type: str | None = None) -> str:
        """Look up leave balances for an employee, optionally filtered by leave_type."""
        try:
            payload: dict[str, Any] = get_leave_balance_records(
                employee_id=employee_id,
                leave_type=leave_type,
            )
        except ValueError as exc:
            payload = {"found": False, "error": True, "validation_error": True, "message": str(exc)}
        return json.dumps(payload)

    @server.tool(
        name="get_employee_leave_summary",
        description=(
            "Retrieve a structured summary across all leave categories (total, used, "
            "and remaining days) for a specific employee_id such as 'E102'."
        ),
    )
    def get_employee_leave_summary(employee_id: str) -> str:
        """Return a summary of all leave balances and totals for an employee."""
        try:
            payload: dict[str, Any] = get_employee_leave_summary_record(employee_id)
        except ValueError as exc:
            payload = {"found": False, "error": True, "validation_error": True, "message": str(exc)}
        return json.dumps(payload)

    return server


mcp = create_mcp_server()


if __name__ == "__main__":
    mcp.run(transport="stdio")
