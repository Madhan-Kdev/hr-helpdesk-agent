"""Tests for startup database initialization and environment-controlled seeding."""

from __future__ import annotations

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database import seed
from app.database.models import Employee, LeaveBalance


def test_default_seed_demo_data_setting_is_disabled() -> None:
    """SEED_DEMO_DATA must default to False so startup does not auto-seed."""
    default_settings = Settings(_env_file=None)
    assert default_settings.SEED_DEMO_DATA is False


def test_startup_initialization_separates_tables_from_optional_seeding(
    monkeypatch,
) -> None:
    """Startup initializes tables without seeding when disabled, and seeds idempotently when enabled."""
    test_engine = create_engine("sqlite:///:memory:", future=True)
    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    monkeypatch.setattr(seed, "engine", test_engine)
    monkeypatch.setattr(seed, "SessionLocal", test_session_local)

    # 1. Startup with seeding disabled: tables created, zero demo rows inserted.
    result_disabled = seed.initialize_database_for_startup(seed_enabled=False)
    assert result_disabled is None

    table_names = set(inspect(test_engine).get_table_names())
    assert {"employees", "leave_balances"}.issubset(table_names)

    with test_session_local() as db:
        assert len(db.execute(select(Employee)).scalars().all()) == 0
        assert len(db.execute(select(LeaveBalance)).scalars().all()) == 0

    # 2. Startup with seeding enabled: demo rows inserted.
    result_first = seed.initialize_database_for_startup(seed_enabled=True)
    assert result_first == {"employees_added": 4, "leaves_added": 12}

    # 3. Repeated startup with seeding enabled: idempotent (0 duplicates added).
    result_second = seed.initialize_database_for_startup(seed_enabled=True)
    assert result_second == {"employees_added": 0, "leaves_added": 0}

    with test_session_local() as db:
        assert len(db.execute(select(Employee)).scalars().all()) == 4
        assert len(db.execute(select(LeaveBalance)).scalars().all()) == 12
