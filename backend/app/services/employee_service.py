"""Controlled, parameterized employee data-access service.

Keeps SQLAlchemy queries strictly isolated from MCP protocol registration.
No unrestricted SQL execution is exposed.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.database.models import Employee, LeaveBalance

logger = logging.getLogger(__name__)

_EMPLOYEE_ID_PATTERN = re.compile(r"^[A-Z]{1,4}\d{2,6}$")
_LEAVE_TYPE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s-]{1,39}$")


def normalize_employee_id(raw_id: str) -> str:
    """Validate and normalize a business employee identifier (e.g. 'E102')."""
    if not isinstance(raw_id, str):
        raise ValueError("employee_id must be a string.")
    normalized = raw_id.strip().upper()
    if not _EMPLOYEE_ID_PATTERN.match(normalized):
        raise ValueError(
            "Invalid employee_id format. Expected format like 'E102'."
        )
    return normalized


def normalize_leave_type(raw_leave_type: str | None) -> str | None:
    """Validate and normalize an optional leave category name."""
    if raw_leave_type is None:
        return None
    if not isinstance(raw_leave_type, str):
        raise ValueError("leave_type must be a string.")
    cleaned = raw_leave_type.strip()
    if not cleaned:
        return None
    if not _LEAVE_TYPE_PATTERN.match(cleaned):
        raise ValueError("Invalid leave_type format.")
    # Strip trailing "leave" word if supplied by user/caller (e.g. "annual leave" -> "Annual").
    cleaned = re.sub(r"\s+leave$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned.title()


def _to_number(value: Any) -> int | float:
    as_float = float(value)
    if as_float.is_integer():
        return int(as_float)
    return round(as_float, 1)


def get_employee_record(
    employee_id: str,
    session_factory: Callable[[], Session] = SessionLocal,
) -> dict[str, Any]:
    """Return non-sensitive employee profile fields for a validated employee_id."""
    normalized_id = normalize_employee_id(employee_id)
    db = session_factory()
    try:
        employee = db.execute(
            select(Employee).where(Employee.employee_id == normalized_id)
        ).scalar_one_or_none()
        if employee is None:
            return {
                "found": False,
                "employee_id": normalized_id,
                "message": f"Employee '{normalized_id}' was not found.",
            }
        return {
            "found": True,
            "employee_id": employee.employee_id,
            "full_name": employee.full_name,
            "department": employee.department,
            "designation": employee.designation,
            "employment_status": employee.employment_status,
        }
    except SQLAlchemyError as exc:
        logger.error("Database error in get_employee_record: %s", type(exc).__name__)
        return {
            "found": False,
            "error": True,
            "message": "Unable to retrieve employee information from the database.",
        }
    finally:
        db.close()


def get_leave_balance_records(
    employee_id: str,
    leave_type: str | None = None,
    session_factory: Callable[[], Session] = SessionLocal,
) -> dict[str, Any]:
    """Return leave balance record(s) for a validated employee_id and optional leave_type."""
    normalized_id = normalize_employee_id(employee_id)
    normalized_type = normalize_leave_type(leave_type)
    db = session_factory()
    try:
        employee = db.execute(
            select(Employee.employee_id, Employee.full_name).where(
                Employee.employee_id == normalized_id
            )
        ).one_or_none()
        if employee is None:
            return {
                "found": False,
                "employee_id": normalized_id,
                "balances": [],
                "message": f"Employee '{normalized_id}' was not found.",
            }

        stmt = select(LeaveBalance).where(LeaveBalance.employee_id == normalized_id)
        if normalized_type:
            stmt = stmt.where(
                func.lower(LeaveBalance.leave_type) == normalized_type.lower()
            )
        stmt = stmt.order_by(LeaveBalance.leave_type.asc())

        rows = list(db.execute(stmt).scalars().all())
        if not rows:
            category_note = f" for leave type '{normalized_type}'" if normalized_type else ""
            return {
                "found": True,
                "employee_id": normalized_id,
                "full_name": employee.full_name,
                "balances": [],
                "message": f"No leave balance records found for employee '{normalized_id}'{category_note}.",
            }

        balances = [
            {
                "leave_type": row.leave_type,
                "total_days": _to_number(row.total_days),
                "used_days": _to_number(row.used_days),
                "remaining_days": _to_number(row.remaining_days),
            }
            for row in rows
        ]
        return {
            "found": True,
            "employee_id": normalized_id,
            "full_name": employee.full_name,
            "balances": balances,
        }
    except SQLAlchemyError as exc:
        logger.error("Database error in get_leave_balance_records: %s", type(exc).__name__)
        return {
            "found": False,
            "error": True,
            "balances": [],
            "message": "Unable to retrieve leave balances from the database.",
        }
    finally:
        db.close()


def get_employee_leave_summary_record(
    employee_id: str,
    session_factory: Callable[[], Session] = SessionLocal,
) -> dict[str, Any]:
    """Return a structured summary across all leave categories for an employee."""
    balance_data = get_leave_balance_records(
        employee_id=employee_id,
        leave_type=None,
        session_factory=session_factory,
    )
    if balance_data.get("error") or not balance_data.get("found"):
        return balance_data

    balances = balance_data.get("balances", [])
    total_allocated = sum(float(b["total_days"]) for b in balances)
    total_used = sum(float(b["used_days"]) for b in balances)
    total_remaining = sum(float(b["remaining_days"]) for b in balances)

    return {
        "found": True,
        "employee_id": balance_data["employee_id"],
        "full_name": balance_data["full_name"],
        "categories": balances,
        "totals": {
            "total_days": _to_number(total_allocated),
            "used_days": _to_number(total_used),
            "remaining_days": _to_number(total_remaining),
        },
    }
