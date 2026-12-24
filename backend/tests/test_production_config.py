"""Tests for Stage 8.5 production configuration validation and FastAPI docs controls."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_application


def test_production_rejects_debug_true() -> None:
    """APP_ENV=production must fail fast when DEBUG=True."""
    with pytest.raises(ValueError, match="DEBUG must be false"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=True,
            DATABASE_URL="postgresql+psycopg://appuser:s3cure_pass@postgres:5432/helpdesk_db",
            CORS_ALLOWED_ORIGINS=["https://helpdesk.example.com"],
        )


def test_production_rejects_placeholder_database_url() -> None:
    """APP_ENV=production must fail fast when DATABASE_URL uses placeholder credentials."""
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            DATABASE_URL="postgresql+psycopg://helpdesk_user:change_me_in_docker_env@postgres:5432/helpdesk_db",
            CORS_ALLOWED_ORIGINS=["https://helpdesk.example.com"],
        )


def test_production_rejects_wildcard_cors() -> None:
    """APP_ENV=production must fail fast when CORS_ALLOWED_ORIGINS includes '*'."""
    with pytest.raises(ValueError, match="CORS_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            DATABASE_URL="postgresql+psycopg://appuser:s3cure_pass@postgres:5432/helpdesk_db",
            CORS_ALLOWED_ORIGINS=["*"],
        )


def test_production_disables_openapi_and_docs_endpoints() -> None:
    """APP_ENV=production disables /docs, /redoc, and /openapi.json."""
    prod_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg://appuser:s3cure_pass@postgres:5432/helpdesk_db",
        CORS_ALLOWED_ORIGINS=["https://helpdesk.example.com"],
    )
    prod_app = create_application(settings=prod_settings)
    prod_app.dependency_overrides[get_settings] = lambda: prod_settings

    client = TestClient(prod_app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json()["docs_url"] is None
