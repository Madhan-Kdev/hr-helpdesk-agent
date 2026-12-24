"""Repeatable fictional demo-data seeding for employees and leave balances.

Run manually against a live PostgreSQL instance (from ``backend/``):
    python -m app.database.seed

Existing employee and leave records are preserved and never overwritten.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import SessionLocal, engine
from app.database.models import Base, Employee, LeaveBalance

DEMO_EMPLOYEES: list[dict] = [
    {
        "employee_id": "E101",
        "full_name": "Priya Nair",
        "department": "Engineering",
        "designation": "Senior Software Engineer",
        "email": "priya.nair@company.example",
        "employment_status": "Active",
        "leaves": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 6},
            {"leave_type": "Sick", "total_days": 10, "used_days": 2},
            {"leave_type": "Casual", "total_days": 7, "used_days": 1},
        ],
    },
    {
        "employee_id": "E102",
        "full_name": "Daniel Brooks",
        "department": "Product Operations",
        "designation": "Operations Specialist",
        "email": "daniel.brooks@company.example",
        "employment_status": "Active",
        "leaves": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 8},
            {"leave_type": "Sick", "total_days": 10, "used_days": 3},
            {"leave_type": "Casual", "total_days": 7, "used_days": 2},
        ],
    },
    {
        "employee_id": "E103",
        "full_name": "Hannah Kim",
        "department": "Human Resources",
        "designation": "HR Business Partner",
        "email": "hannah.kim@company.example",
        "employment_status": "Active",
        "leaves": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 4},
            {"leave_type": "Sick", "total_days": 10, "used_days": 1},
            {"leave_type": "Casual", "total_days": 7, "used_days": 3},
        ],
    },
    {
        "employee_id": "E104",
        "full_name": "Marcus Rivera",
        "department": "IT Infrastructure",
        "designation": "Systems Administrator",
        "email": "marcus.rivera@company.example",
        "employment_status": "On Leave",
        "leaves": [
            {"leave_type": "Annual", "total_days": 20, "used_days": 12},
            {"leave_type": "Sick", "total_days": 10, "used_days": 4},
            {"leave_type": "Casual", "total_days": 7, "used_days": 2},
        ],
    },
]


def seed_demo_data(db: Session) -> dict[str, int]:
    """Insert fictional demo employees and leave balances idempotently."""
    employees_added = 0
    leaves_added = 0

    for entry in DEMO_EMPLOYEES:
        emp_id = entry["employee_id"]
        existing_emp = db.execute(
            select(Employee).where(Employee.employee_id == emp_id)
        ).scalar_one_or_none()

        if existing_emp is None:
            existing_emp = Employee(
                employee_id=emp_id,
                full_name=entry["full_name"],
                department=entry["department"],
                designation=entry["designation"],
                email=entry["email"],
                employment_status=entry["employment_status"],
            )
            db.add(existing_emp)
            db.flush()
            employees_added += 1

        for leave in entry["leaves"]:
            existing_leave = db.execute(
                select(LeaveBalance).where(
                    LeaveBalance.employee_id == emp_id,
                    LeaveBalance.leave_type == leave["leave_type"],
                )
            ).scalar_one_or_none()

            if existing_leave is None:
                total = float(leave["total_days"])
                used = float(leave["used_days"])
                db.add(
                    LeaveBalance(
                        employee_id=emp_id,
                        leave_type=leave["leave_type"],
                        total_days=total,
                        used_days=used,
                        remaining_days=total - used,
                    )
                )
                leaves_added += 1

    db.commit()
    return {"employees_added": employees_added, "leaves_added": leaves_added}


def init_database() -> None:
    """Create missing database tables for fresh initialization.

    Note: ``Base.metadata.create_all()`` handles fresh database initialization
    only and is not a schema migration mechanism for existing tables.
    """
    Base.metadata.create_all(bind=engine)


def init_and_seed() -> dict[str, int]:
    """Create missing tables and idempotently insert fictional demo records."""
    init_database()
    db = SessionLocal()
    try:
        return seed_demo_data(db)
    finally:
        db.close()


def initialize_database_for_startup(
    seed_enabled: bool | None = None,
) -> dict[str, int] | None:
    """Initialize tables on startup and seed demo data only when explicitly enabled."""
    init_database()
    should_seed = get_settings().SEED_DEMO_DATA if seed_enabled is None else seed_enabled
    if not should_seed:
        return None
    db = SessionLocal()
    try:
        return seed_demo_data(db)
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize tables and optionally seed demo data.")
    parser.add_argument(
        "--startup",
        action="store_true",
        help="Initialize tables and seed demo data only if SEED_DEMO_DATA=true.",
    )
    args = parser.parse_args()
    if args.startup:
        summary = initialize_database_for_startup()
        if summary is None:
            print("Database tables initialized (demo seeding disabled).")
        else:
            print(f"Database tables initialized and seeded: {summary}")
    else:
        summary = init_and_seed()
        print(f"Seed complete: {summary}")
