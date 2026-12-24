"""Pydantic schemas for root and health check endpoints."""

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Response model for the root service information endpoint."""

    service: str
    message: str
    environment: str
    api_version: str
    docs_url: str | None = None


class HealthResponse(BaseModel):
    """Response model for the application health check endpoint."""

    status: str
    app_name: str
    api_version: str


class DatabaseHealthResponse(BaseModel):
    """Response model for the PostgreSQL connectivity check endpoint."""

    status: str
    database: str
    message: str
