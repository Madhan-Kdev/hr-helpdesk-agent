"""Health check endpoints for application and database readiness."""

import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.connection import get_db, ping_database
from app.schemas.health import DatabaseHealthResponse, HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "/",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Application health check",
)
def get_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return application liveness status, name, and API version."""
    return HealthResponse(
        status="healthy",
        app_name=settings.APP_NAME,
        api_version=settings.API_VERSION,
    )


@router.get(
    "/database",
    response_model=DatabaseHealthResponse,
    status_code=status.HTTP_200_OK,
    summary="PostgreSQL database health check",
)
def get_database_health(db: Session = Depends(get_db)) -> DatabaseHealthResponse | JSONResponse:
    """Verify PostgreSQL connectivity by executing a lightweight SELECT 1 query."""
    try:
        is_connected = ping_database(db)
        if not is_connected:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=DatabaseHealthResponse(
                    status="unhealthy",
                    database="disconnected",
                    message="Database connectivity check returned an unexpected result.",
                ).model_dump(),
            )
        return DatabaseHealthResponse(
            status="healthy",
            database="connected",
            message="PostgreSQL connection is active.",
        )
    except SQLAlchemyError as exc:
        # Log only the exception type so credentials in connection strings are never exposed.
        logger.error("Database health check failed: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=DatabaseHealthResponse(
                status="unhealthy",
                database="disconnected",
                message="Unable to connect to the PostgreSQL database.",
            ).model_dump(),
        )
