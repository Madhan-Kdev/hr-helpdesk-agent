"""Tests for Phase 4 MCP server, client, employee data access, and LangGraph routing."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.agents.graph import run_helpdesk_agent
from app.agents.nodes.route_question import classify_question_intent, route_question
from app.core.config import Settings, get_settings
from app.database.models import Base, Employee, LeaveBalance
from app.database.seed import seed_demo_data
from app.main import app
from app.mcp.client import EmployeeMCPClient, MCPClientError, get_mcp_client
from app.mcp.server import create_mcp_server
from app.services.employee_service import (
    get_employee_leave_summary_record,
    get_employee_record,
    get_leave_balance_records,
    normalize_employee_id,
    normalize_leave_type,
)
from app.services.rag_service import get_rag_service


@pytest.fixture
def sqlite_db_path(tmp_path: Path) -> Path:
    """Create and seed an isolated SQLite database file for unit & stdio MCP tests."""
    db_file = tmp_path / "test_employees.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        seed_demo_data(session)
        # Re-run to verify idempotency (no duplicates)
        second = seed_demo_data(session)
        assert second == {"employees_added": 0, "leaves_added": 0}
    engine.dispose()
    return db_file


@pytest.fixture
def sqlite_session_factory(sqlite_db_path: Path):
    engine = create_engine(f"sqlite:///{sqlite_db_path.as_posix()}")
    Session = sessionmaker(bind=engine)
    try:
        yield Session
    finally:
        engine.dispose()


def test_seed_data_consistency(sqlite_session_factory) -> None:
    """Demo seed creates E102 and internally consistent leave balances."""
    with sqlite_session_factory() as db:
        emp = db.query(Employee).filter_by(employee_id="E102").one()
        assert emp.full_name == "Daniel Brooks"
        leaves = db.query(LeaveBalance).filter_by(employee_id="E102").all()
        assert len(leaves) == 3
        for row in leaves:
            assert float(row.remaining_days) == float(row.total_days) - float(row.used_days)


def test_employee_service_validation_and_queries(sqlite_session_factory) -> None:
    """Employee data-access functions validate inputs and return structured results."""
    assert normalize_employee_id(" e102 ") == "E102"
    assert normalize_leave_type("annual leave") == "Annual"
    with pytest.raises(ValueError):
        normalize_employee_id("DROP TABLE employees;")

    emp = get_employee_record("E102", session_factory=sqlite_session_factory)
    assert emp["found"] is True
    assert emp["department"] == "Product Operations"
    assert "email" not in emp

    missing = get_employee_record("E999", session_factory=sqlite_session_factory)
    assert missing["found"] is False

    annual = get_leave_balance_records(
        "E102", leave_type="Annual", session_factory=sqlite_session_factory
    )
    assert annual["found"] is True
    assert len(annual["balances"]) == 1
    assert annual["balances"][0]["remaining_days"] == 12

    all_bal = get_leave_balance_records(
        "E102", leave_type=None, session_factory=sqlite_session_factory
    )
    assert len(all_bal["balances"]) == 3

    summary = get_employee_leave_summary_record(
        "E102", session_factory=sqlite_session_factory
    )
    assert summary["found"] is True
    assert len(summary["categories"]) == 3
    assert summary["totals"]["total_days"] == 37
    assert summary["totals"]["used_days"] == 13
    assert summary["totals"]["remaining_days"] == 24


def test_employee_service_handles_database_error_safely() -> None:
    """SQLAlchemy errors never leak raw SQL or credentials."""
    failing_session = MagicMock()
    failing_session.execute.side_effect = OperationalError(
        "SELECT 1", {}, Exception("secret_pg_password")
    )

    result = get_employee_record("E102", session_factory=lambda: failing_session)
    assert result["found"] is False
    assert result["error"] is True
    assert "secret_pg_password" not in result["message"]


def test_mcp_server_initializes_and_registers_expected_tools() -> None:
    """FastMCP server initializes and exposes only explicit employee-data tools."""
    server = create_mcp_server()
    tools = asyncio.run(server.list_tools())
    tool_names = {tool.name for tool in tools}
    assert tool_names == {
        "get_employee",
        "get_leave_balance",
        "get_employee_leave_summary",
    }


def test_real_mcp_stdio_protocol_integration(sqlite_db_path: Path) -> None:
    """End-to-end MCP client/server communication over real stdio JSON-RPC transport.

    Uses an isolated temporary SQLite database via DATABASE_URL so this test
    verifies real MCP protocol framing without requiring a live PostgreSQL server.
    """
    client = EmployeeMCPClient(
        extra_env={"DATABASE_URL": f"sqlite:///{sqlite_db_path.as_posix()}"},
    )

    tools = client.list_tools()
    tool_names = {t["name"] for t in tools}
    assert tool_names == {
        "get_employee",
        "get_leave_balance",
        "get_employee_leave_summary",
    }

    emp_result = client.call_tool("get_employee", {"employee_id": "E102"})
    assert emp_result["found"] is True
    assert emp_result["full_name"] == "Daniel Brooks"

    leave_result = client.call_tool(
        "get_leave_balance", {"employee_id": "E102", "leave_type": "Annual"}
    )
    assert leave_result["found"] is True
    assert leave_result["balances"][0]["remaining_days"] == 12

    summary_result = client.call_tool(
        "get_employee_leave_summary", {"employee_id": "E102"}
    )
    assert summary_result["found"] is True
    assert summary_result["totals"]["remaining_days"] == 24

    not_found = client.call_tool("get_employee", {"employee_id": "E999"})
    assert not_found["found"] is False

    invalid = client.call_tool("get_employee", {"employee_id": "BAD;SQL"})
    assert invalid["error"] is True
    assert invalid.get("validation_error") is True


def test_mcp_client_handles_connection_failure() -> None:
    """MCPClientError is raised safely when the server module cannot be started."""
    bad_client = EmployeeMCPClient(server_module="app.mcp.does_not_exist")
    with pytest.raises(MCPClientError):
        bad_client.list_tools()


def test_langgraph_routing_distinguishes_rag_and_mcp() -> None:
    """Deterministic router directs policy queries to RAG and employee queries to MCP."""
    assert classify_question_intent("What is the annual leave carry-over policy?") == "hr_policy"
    assert classify_question_intent("How do I request VPN access?") == "it_policy"
    assert classify_question_intent("Show employee details for E102") == "employee_profile"
    assert classify_question_intent("What is the annual leave balance for E102?") == "leave_balance"
    assert classify_question_intent("Give me the leave summary for employee E102") == "leave_summary"
    assert classify_question_intent("Check my leave balance") == "unsupported"

    routed = route_question({"question": "What is the annual leave balance for E102?"})
    assert routed["route_target"] == "mcp"
    assert routed["mcp_tool_name"] == "get_leave_balance"
    assert routed["mcp_tool_args"] == {"employee_id": "E102", "leave_type": "Annual"}


def test_langgraph_mcp_profile_balance_summary_not_found_and_unavailable() -> None:
    """LangGraph executes MCP branch cleanly for all tool outcomes."""
    settings = Settings(GROQ_API_KEY="")
    mock_rag = MagicMock()
    mock_mcp = MagicMock()

    mock_mcp.call_tool.return_value = {
        "found": True,
        "employee_id": "E102",
        "full_name": "Daniel Brooks",
        "department": "Product Operations",
        "designation": "Operations Specialist",
        "employment_status": "Active",
    }
    state_profile = run_helpdesk_agent(
        question="Show employee details for E102",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    mock_rag.retrieve.assert_not_called()
    assert state_profile["mode"] == "mcp_tool"
    assert "Daniel Brooks" in state_profile["final_response"]["answer"]

    mock_mcp.call_tool.return_value = {
        "found": True,
        "employee_id": "E102",
        "full_name": "Daniel Brooks",
        "balances": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 8, "remaining_days": 12}
        ],
    }
    state_bal = run_helpdesk_agent(
        question="What is the annual leave balance for E102?",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert state_bal["mode"] == "mcp_tool"
    assert "12 remaining" in state_bal["final_response"]["answer"]

    mock_mcp.call_tool.return_value = {
        "found": True,
        "employee_id": "E102",
        "full_name": "Daniel Brooks",
        "categories": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 8, "remaining_days": 12}
        ],
        "totals": {"total_days": 20, "used_days": 8, "remaining_days": 12},
    }
    state_sum = run_helpdesk_agent(
        question="Give me the leave summary for E102",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert state_sum["mode"] == "mcp_tool"
    assert "Total Across All Categories" in state_sum["final_response"]["answer"]

    mock_mcp.call_tool.return_value = {
        "found": False,
        "employee_id": "E999",
        "message": "Employee 'E999' was not found.",
    }
    state_missing = run_helpdesk_agent(
        question="Show employee details for E999",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert state_missing["mode"] == "mcp_not_found"
    assert "not found" in state_missing["final_response"]["answer"].lower()

    mock_mcp.call_tool.side_effect = MCPClientError("down")
    state_down = run_helpdesk_agent(
        question="Show employee details for E102",
        rag_service=mock_rag,
        settings=settings,
        mcp_client=mock_mcp,
    )
    assert state_down["mode"] == "mcp_unavailable"
    assert state_down["final_response"]["sources"] == []


def test_chat_api_returns_503_when_mcp_unavailable() -> None:
    """POST /api/v1/chat/ returns HTTP 503 with mode='mcp_unavailable'."""
    mock_rag = MagicMock()
    mock_mcp = MagicMock()
    mock_mcp.call_tool.side_effect = MCPClientError("unreachable")
    app.dependency_overrides[get_rag_service] = lambda: mock_rag
    app.dependency_overrides[get_mcp_client] = lambda: mock_mcp
    app.dependency_overrides[get_settings] = lambda: Settings(GROQ_API_KEY="")
    try:
        client = TestClient(app)
        response = client.post(
            "/api/v1/chat/",
            json={"question": "What is the leave balance for employee E102?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    payload = response.json()
    assert payload["mode"] == "mcp_unavailable"
    assert payload["sources"] == []
