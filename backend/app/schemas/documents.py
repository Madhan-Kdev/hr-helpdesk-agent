"""Pydantic schemas for policy document listing and RAG ingestion."""

from pydantic import BaseModel


class DocumentInfo(BaseModel):
    """Metadata summary for a single indexed policy document."""

    filename: str
    title: str
    category: str
    chunk_count: int
    size_bytes: int


class DocumentsListResponse(BaseModel):
    """Response listing all indexed HR/IT policy documents."""

    total_documents: int
    total_chunks: int
    documents: list[DocumentInfo]


class IngestResponse(BaseModel):
    """Response returned after rebuilding the RAG policy index."""

    status: str
    documents_indexed: int
    chunks_indexed: int
