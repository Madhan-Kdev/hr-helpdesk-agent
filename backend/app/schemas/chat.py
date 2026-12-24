"""Pydantic schemas for RAG-backed helpdesk chat endpoints."""

from pydantic import BaseModel, Field


class SourceCitation(BaseModel):
    """Citation referencing a retrieved policy chunk."""

    index: int
    source: str
    title: str
    section: str
    score: float
    excerpt: str


class ChatRequest(BaseModel):
    """User inquiry payload for the helpdesk chat endpoint."""

    question: str = Field(
        ...,
        min_length=2,
        max_length=1000,
        description="Employee HR policy or IT support question.",
    )


class ChatResponse(BaseModel):
    """Grounded helpdesk answer with supporting policy citations."""

    answer: str
    sources: list[SourceCitation]
    mode: str
    model: str | None = None
