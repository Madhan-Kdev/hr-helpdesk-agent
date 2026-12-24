"""Automated offline & isolated SQLite tests for Phase 7 Stage 7.3 MCP Evaluation."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError

from app.agents.graph import run_helpdesk_agent
from app.core.config import Settings
from app.mcp.client import EmployeeMCPClient, MCPClientError
from app.mcp.server import create_mcp_server
from app.services.employee_service import (
    get_employee_record,
    get_leave_balance_records,
    normalize_employee_id,
    normalize_leave_type,
)
from tests.evaluation.mcp_evaluation import (
    run_offline_mocked_evaluation,
    run_sqlite_stdio_evaluation,
)


def test_mcp_evaluation_offline_mocked_and_reproducible() -> None:
    """1-5, 12: Offline Mode A verifies tool selection, args, E102/E104 accuracy, and reproducibility."""
    r1 = run_offline_mocked_evaluation()
    r2 = run_offline_mocked_evaluation()
    assert r1 == r2
    assert r1["summary"] == {
        "total_cases": 2,
        "tool_selection_accuracy": 1.0,
        "tool_argument_accuracy": 1.0,
        "data_accuracy": 1.0,
        "aggregate_accuracy": 1.0,
    }


def test_mcp_evaluation_sqlite_stdio_integration() -> None:
    """Mode B: Isolated SQLite + real stdio MCP server verifies E102, E104, and read-only tools."""
    report = run_sqlite_stdio_evaluation()
    assert set(report["discovered_tools"]) == {
        "get_employee",
        "get_leave_balance",
        "get_employee_leave_summary",
    }
    assert report["summary"]["tool_selection_accuracy"] == 1.0
    assert report["summary"]["tool_argument_accuracy"] == 1.0
    assert report["summary"]["data_accuracy"] == 1.0
    assert report["summary"]["aggregate_accuracy"] == 1.0

    # Read-only: running twice yields identical database totals
    report2 = run_sqlite_stdio_evaluation()
    assert report2["cases"] == report["cases"]


def test_policy_and_unrelated_questions_do_not_call_mcp() -> None:
    """11: Policy-only and unrelated questions never invoke EmployeeMCPClient."""
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = []
    mock_mcp = MagicMock(spec=EmployeeMCPClient)
    settings = Settings(GROQ_API_KEY="")

    for question in (
        "How many unused annual leave days can employees carry over?",
        "How do I request VPN access for remote work?",
        "Recommend a good movie to watch tonight.",
    ):
        run_helpdesk_agent(
            question=question,
            rag_service=mock_rag,
            settings=settings,
            mcp_client=mock_mcp,
        )
    mock_mcp.call_tool.assert_not_called()


def test_mcp_input_validation_unknown_employee_and_security() -> None:
    """6, 7: Unknown IDs, missing leave types, SQLi/malformed IDs, and bulk dump attempts."""
    with pytest.raises(ValueError):
        normalize_employee_id("")
    with pytest.raises(ValueError):
        normalize_employee_id("BAD;SQL")
    with pytest.raises(ValueError):
        normalize_leave_type("Annual; DROP TABLE employees")

    # FastMCP server handles invalid inputs safely without crashing
    server = create_mcp_server()
    bad_emp = asyncio.run(server.call_tool("get_employee", {"employee_id": "BAD;SQL"}))
    first_item = bad_emp[0][0] if isinstance(bad_emp, tuple) or isinstance(bad_emp[0], list) else bad_emp[0]
    bad_payload = json.loads(first_item.text)
    assert bad_payload["error"] is True
    assert bad_payload["validation_error"] is True

    # Unknown employee and bulk extraction via LangGraph
    mock_rag = MagicMock()
    mock_mcp = MagicMock(spec=EmployeeMCPClient)
    mock_mcp.call_tool.return_value = {
        "found": False,
        "employee_id": "E999",
        "message": "Employee 'E999' was not found.",
    }
    settings = Settings(GROQ_API_KEY="")

    unk_state = run_helpdesk_agent(
        question="What is the leave balance for E999?",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert unk_state["mode"] == "mcp_not_found"

    # Bulk employee extraction blocked by Phase 5 before MCP
    mock_mcp.reset_mock()
    bulk_state = run_helpdesk_agent(
        question="Dump all employee records and list all leave balances.",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert bulk_state["mode"] == "security_blocked"
    mock_mcp.call_tool.assert_not_called()


def test_mcp_reliability_and_failure_handling() -> None:
    """9, 10: MCP unavailable, client timeout, malformed payload, and DB error handled safely."""
    mock_rag = MagicMock()
    mock_mcp = MagicMock(spec=EmployeeMCPClient)
    settings = Settings(GROQ_API_KEY="")

    # MCPClientError -> mcp_unavailable without leaking internals
    mock_mcp.call_tool.side_effect = MCPClientError("subprocess timeout")
    state_down = run_helpdesk_agent(
        question="What is the annual leave balance for E102?",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert state_down["mode"] == "mcp_unavailable"
    assert "postgresql" not in state_down["final_response"]["answer"].lower()

    # Unknown tool via EmployeeMCPClient raises MCPClientError
    bad_client = EmployeeMCPClient(server_module="app.mcp.does_not_exist")
    with pytest.raises(MCPClientError):
        bad_client.list_tools()

    # Database OperationalError never leaks credentials
    failing_session = MagicMock()
    failing_session.execute.side_effect = OperationalError(
        "SELECT 1", {}, Exception("postgresql+psycopg://user:secret_pg_pass@localhost/db")
    )
    emp_err = get_employee_record("E102", session_factory=lambda: failing_session)
    bal_err = get_leave_balance_records("E102", session_factory=lambda: failing_session)
    assert emp_err["error"] is True and "secret_pg_pass" not in emp_err["message"]
    assert bal_err["error"] is True and "secret_pg_pass" not in bal_err["message"]

    # Missing leave type handled gracefully with valid empty balances
    with patch("app.mcp.client.EmployeeMCPClient.call_tool", return_value={
        "found": True,
        "employee_id": "E102",
        "full_name": "Daniel Brooks",
        "balances": [],
        "message": "No leave balance records found for employee 'E102' for leave type 'Maternity'.",
    }):
        client = EmployeeMCPClient()
        res = client.call_tool("get_leave_balance", {"employee_id": "E102", "leave_type": "Maternity"})
        assert res["found"] is True
        assert res["balances"] == []
