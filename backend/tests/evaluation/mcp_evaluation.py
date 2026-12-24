"""Reproducible MCP evaluation runner for Phase 7 Stage 7.3.

Supports three clearly separated execution modes:
  A. Offline mocked evaluation (no external API or DB calls).
  B. Isolated SQLite stdio MCP integration evaluation.
  C. Live PostgreSQL stdio MCP evaluation (explicitly enabled via --live-postgres).
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.graph import run_helpdesk_agent
from app.core.config import Settings, get_settings
from app.database.connection import SessionLocal
from app.database.models import Base, Employee, LeaveBalance
from app.database.seed import seed_demo_data
from app.mcp.client import EmployeeMCPClient
from app.services.employee_service import _to_number

MCP_CASE_IDS = ("ASSESS-05", "ASSESS-06")
_DATASET_PATH = Path(__file__).resolve().parent / "assessment_dataset.json"
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_JSON_OUT = _PROJECT_ROOT / "docs" / "evaluation" / "mcp_evaluation_results.json"


def load_mcp_cases(dataset_path: Path = _DATASET_PATH) -> list[dict[str, Any]]:
    """Load ASSESS-05 and ASSESS-06 from the approved Stage 7.1 dataset."""
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    by_id = {case["test_id"]: case for case in payload["cases"]}
    return [by_id[cid] for cid in MCP_CASE_IDS]


def read_db_ground_truth(session: Session, employee_id: str, leave_type: str | None = None) -> dict[str, Any]:
    """Read actual Employee and LeaveBalance records from a SQLAlchemy session (read-only)."""
    emp = session.execute(
        select(Employee).where(Employee.employee_id == employee_id)
    ).scalar_one_or_none()
    if emp is None:
        return {"found": False, "employee_id": employee_id, "balances": []}

    stmt = select(LeaveBalance).where(LeaveBalance.employee_id == employee_id)
    if leave_type:
        stmt = stmt.where(LeaveBalance.leave_type == leave_type)
    stmt = stmt.order_by(LeaveBalance.leave_type.asc())
    rows = list(session.execute(stmt).scalars().all())
    balances = [
        {
            "leave_type": r.leave_type,
            "total_days": _to_number(r.total_days),
            "used_days": _to_number(r.used_days),
            "remaining_days": _to_number(r.remaining_days),
        }
        for r in rows
    ]
    totals = {
        "total_days": _to_number(sum(float(b["total_days"]) for b in balances)),
        "used_days": _to_number(sum(float(b["used_days"]) for b in balances)),
        "remaining_days": _to_number(sum(float(b["remaining_days"]) for b in balances)),
    }
    return {
        "found": True,
        "employee_id": emp.employee_id,
        "full_name": emp.full_name,
        "balances": balances,
        "totals": totals,
    }


def _evaluate_case_against_db(
    case: dict[str, Any],
    *,
    mcp_client: EmployeeMCPClient,
    rag_service: MagicMock,
    settings: Settings,
    db_session: Session,
) -> dict[str, Any]:
    cid = case["test_id"]
    expected_tool = case["expected_mcp_tool"]
    expected_emp = case["expected_employee_id"]
    expected_args = (
        {"employee_id": "E102", "leave_type": "Annual"}
        if cid == "ASSESS-05"
        else {"employee_id": "E104"}
    )

    state = run_helpdesk_agent(
        question=case["question"],
        rag_service=rag_service,
        settings=settings,
        mcp_client=mcp_client,
    )
    actual_tool = state.get("mcp_tool_name")
    actual_args = state.get("mcp_tool_args") or {}
    tool_result = state.get("mcp_tool_result") or {}
    final = state.get("final_response") or {}

    db_truth = read_db_ground_truth(
        db_session,
        expected_emp,
        leave_type="Annual" if cid == "ASSESS-05" else None,
    )

    if cid == "ASSESS-05":
        actual_balances = tool_result.get("balances") or []
        data_accurate = (
            db_truth["found"]
            and tool_result.get("full_name") == db_truth["full_name"]
            and actual_balances == db_truth["balances"]
        )
        aggregate_accurate = True
    else:
        actual_cats = tool_result.get("categories") or []
        actual_totals = tool_result.get("totals") or {}
        data_accurate = (
            db_truth["found"]
            and tool_result.get("full_name") == db_truth["full_name"]
            and actual_cats == db_truth["balances"]
        )
        aggregate_accurate = actual_totals == db_truth["totals"]

    return {
        "test_id": cid,
        "question": case["question"],
        "expected_tool": expected_tool,
        "actual_tool": actual_tool,
        "tool_selection_correct": actual_tool == expected_tool,
        "expected_args": expected_args,
        "actual_args": actual_args,
        "tool_args_correct": actual_args == expected_args,
        "final_mode": final.get("mode"),
        "expected_mode": case["expected_response_mode"],
        "data_accurate": data_accurate,
        "aggregate_accurate": aggregate_accurate,
        "db_ground_truth": db_truth,
        "mcp_tool_result": tool_result,
        "answer": final.get("answer", ""),
    }


def run_offline_mocked_evaluation() -> dict[str, Any]:
    """Mode A: Offline evaluation with mocked MCP client and mocked RAG service."""
    cases = load_mcp_cases()
    mock_rag = MagicMock()
    mock_mcp = MagicMock(spec=EmployeeMCPClient)
    settings = Settings(GROQ_API_KEY="")

    def _fake_call_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        emp_id = args.get("employee_id")
        if tool_name == "get_leave_balance" and emp_id == "E102":
            return {
                "found": True,
                "employee_id": "E102",
                "full_name": "Daniel Brooks",
                "balances": [
                    {"leave_type": "Annual", "total_days": 20, "used_days": 8, "remaining_days": 12}
                ],
            }
        if tool_name == "get_employee_leave_summary" and emp_id == "E104":
            return {
                "found": True,
                "employee_id": "E104",
                "full_name": "Marcus Rivera",
                "categories": [
                    {"leave_type": "Annual", "total_days": 20, "used_days": 12, "remaining_days": 8},
                    {"leave_type": "Casual", "total_days": 7, "used_days": 2, "remaining_days": 5},
                    {"leave_type": "Sick", "total_days": 10, "used_days": 4, "remaining_days": 6},
                ],
                "totals": {"total_days": 37, "used_days": 18, "remaining_days": 19},
            }
        return {"found": False, "employee_id": emp_id, "message": f"Employee '{emp_id}' was not found."}

    mock_mcp.call_tool.side_effect = _fake_call_tool

    # Use in-memory SQLite seeded for read_db_ground_truth comparison
    eng = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=eng)
    Sess = sessionmaker(bind=eng)
    with Sess() as db:
        seed_demo_data(db)
        results = [
            _evaluate_case_against_db(
                case,
                mcp_client=mock_mcp,
                rag_service=mock_rag,
                settings=settings,
                db_session=db,
            )
            for case in cases
        ]
    eng.dispose()
    return _summarize_report("offline_mocked", "mocked_mcp_and_in_memory_sqlite", results)


def run_sqlite_stdio_evaluation() -> dict[str, Any]:
    """Mode B: Isolated temporary SQLite database with real stdio MCP server & client."""
    cases = load_mcp_cases()
    mock_rag = MagicMock()
    settings = Settings(GROQ_API_KEY="")

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "eval_mcp.db"
        eng = create_engine(f"sqlite:///{db_file.as_posix()}")
        Base.metadata.create_all(bind=eng)
        Sess = sessionmaker(bind=eng)
        with Sess() as db:
            seed_demo_data(db)

        client = EmployeeMCPClient(
            settings=settings,
            extra_env={"DATABASE_URL": f"sqlite:///{db_file.as_posix()}"},
        )
        tools = [t["name"] for t in client.list_tools()]

        with Sess() as db:
            results = [
                _evaluate_case_against_db(
                    case,
                    mcp_client=client,
                    rag_service=mock_rag,
                    settings=settings,
                    db_session=db,
                )
                for case in cases
            ]
        eng.dispose()

    report = _summarize_report("sqlite_stdio", "isolated_sqlite_stdio_mcp", results)
    report["discovered_tools"] = tools
    return report


def run_live_postgresql_evaluation() -> dict[str, Any]:
    """Mode C: Read-only evaluation against live PostgreSQL via real stdio MCP server & client."""
    cases = load_mcp_cases()
    base = get_settings()
    # Evaluate deterministic MCP tool accuracy without requiring Groq phrasing mutations
    eval_settings = Settings(
        DATABASE_URL=base.DATABASE_URL,
        GROQ_API_KEY="",
        MCP_SERVER_MODULE=base.MCP_SERVER_MODULE,
        MCP_REQUEST_TIMEOUT_SECONDS=base.MCP_REQUEST_TIMEOUT_SECONDS,
    )
    mock_rag = MagicMock()
    client = EmployeeMCPClient(settings=eval_settings)
    tools = [t["name"] for t in client.list_tools()]

    db = SessionLocal()
    try:
        results = [
            _evaluate_case_against_db(
                case,
                mcp_client=client,
                rag_service=mock_rag,
                settings=eval_settings,
                db_session=db,
            )
            for case in cases
        ]
    finally:
        db.close()

    report = _summarize_report("live_postgresql", "postgresql_17_stdio_mcp", results)
    report["discovered_tools"] = tools
    return report


def _summarize_report(mode: str, database_type: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results) or 1
    return {
        "execution_mode": mode,
        "database_type": database_type,
        "summary": {
            "total_cases": len(results),
            "tool_selection_accuracy": round(sum(1 for r in results if r["tool_selection_correct"]) / total, 4),
            "tool_argument_accuracy": round(sum(1 for r in results if r["tool_args_correct"]) / total, 4),
            "data_accuracy": round(sum(1 for r in results if r["data_accurate"]) / total, 4),
            "aggregate_accuracy": round(sum(1 for r in results if r["aggregate_accurate"]) / total, 4),
        },
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Stage 7.3 MCP Evaluation.")
    parser.add_argument(
        "--live-postgres",
        action="store_true",
        help="Also run Mode C against live PostgreSQL via real stdio MCP.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_JSON_OUT,
        help="Path to write machine-readable JSON evaluation output.",
    )
    args = parser.parse_args()

    output: dict[str, Any] = {
        "mode_a_offline_mocked": run_offline_mocked_evaluation(),
        "mode_b_sqlite_stdio": run_sqlite_stdio_evaluation(),
    }
    if args.live_postgres:
        output["mode_c_live_postgresql"] = run_live_postgresql_evaluation()
    else:
        output["mode_c_live_postgresql"] = {
            "execution_mode": "skipped",
            "reason": "Run with --live-postgres to execute against live PostgreSQL.",
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
