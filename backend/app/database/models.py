"""SQLAlchemy 2.x ORM models for employee records and leave balances."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


class Employee(Base):
    """Employee profile record.

    NOTE: ``employee_id`` is a business lookup identifier only and must NOT be
    treated as an authentication mechanism.
    """

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    designation: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    employment_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="Active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

    leave_balances: Mapped[list["LeaveBalance"]] = relationship(
        back_populates="employee",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class LeaveBalance(Base):
    """Per-employee leave entitlement and usage record."""

    __tablename__ = "leave_balances"
    __table_args__ = (
        UniqueConstraint("employee_id", "leave_type", name="uq_employee_leave_type"),
        CheckConstraint("total_days >= 0", name="ck_leave_total_non_negative"),
        CheckConstraint("used_days >= 0", name="ck_leave_used_non_negative"),
        CheckConstraint("remaining_days >= 0", name="ck_leave_remaining_non_negative"),
        Index("ix_leave_balances_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("employees.employee_id", ondelete="CASCADE"),
        nullable=False,
    )
    leave_type: Mapped[str] = mapped_column(String(40), nullable=False)
    total_days: Mapped[float] = mapped_column(Numeric(5, 1), nullable=False)
    used_days: Mapped[float] = mapped_column(Numeric(5, 1), nullable=False)
    remaining_days: Mapped[float] = mapped_column(Numeric(5, 1), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

    employee: Mapped[Employee] = relationship(back_populates="leave_balances")
