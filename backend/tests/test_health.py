"""Unit tests for root and health check endpoints."""

import os
from collections.abc import Generator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.database.connection import get_db
from app.main import app


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> Generator[None, None, None]:
    """Ensure FastAPI dependency overrides are reset after each test."""
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    """Provide a FastAPI TestClient instance."""
    return TestClient(app)


def test_root_endpoint(client: TestClient) -> None:
    """GET / returns welcome message and service metadata."""
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    settings = get_settings()
    assert payload == {
        "service": settings.APP_NAME,
        "message": "Welcome to the HR/IT Helpdesk Agent API.",
        "environment": settings.APP_ENV,
        "api_version": settings.API_VERSION,
        "docs_url": "/docs",
    }


def test_health_endpoint_status_and_structure(client: TestClient) -> None:
    """GET /api/v1/health/ returns 200 and expected health payload structure."""
    response = client.get("/api/v1/health/")

    assert response.status_code == 200
    payload = response.json()
    settings = get_settings()

    assert set(payload.keys()) == {"status", "app_name", "api_version"}
    assert payload["status"] == "healthy"
    assert payload["app_name"] == settings.APP_NAME
    assert payload["api_version"] == settings.API_VERSION


def test_database_health_success(client: TestClient) -> None:
    """GET /api/v1/health/database returns 200 when SELECT 1 succeeds."""
    mock_session = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one.return_value = 1
    mock_session.execute.return_value = mock_result

    def override_get_db() -> Generator[MagicMock, None, None]:
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db

    response = client.get("/api/v1/health/database")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "connected",
        "message": "PostgreSQL connection is active.",
    }
    mock_session.execute.assert_called_once()


def test_database_health_failure_returns_503(client: TestClient) -> None:
    """GET /api/v1/health/database returns 503 without leaking secrets on DB error."""
    mock_session = MagicMock()
    mock_session.execute.side_effect = OperationalError(
        "SELECT 1", {}, Exception("connection refused: secret_password_never_exposed")
    )

    def override_get_db() -> Generator[MagicMock, None, None]:
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db

    response = client.get("/api/v1/health/database")

    assert response.status_code == 503
    payload = response.json()
    assert payload == {
        "status": "unhealthy",
        "database": "disconnected",
        "message": "Unable to connect to the PostgreSQL database.",
    }
    assert "secret_password_never_exposed" not in response.text


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests require a live PostgreSQL instance (set RUN_INTEGRATION_TESTS=1).",
)
def test_database_health_integration(client: TestClient) -> None:
    """Integration test verifying live PostgreSQL connectivity."""
    response = client.get("/api/v1/health/database")
    assert response.status_code == 200
    assert response.json()["database"] == "connected"
