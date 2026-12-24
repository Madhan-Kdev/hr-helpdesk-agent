"""Policy document listing and RAG ingestion endpoints."""

from fastapi import APIRouter, Depends, status

from app.schemas.documents import DocumentInfo, DocumentsListResponse, IngestResponse
from app.services.rag_service import PolicyRAGService, get_rag_service

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get(
    "/",
    response_model=DocumentsListResponse,
    status_code=status.HTTP_200_OK,
    summary="List indexed HR/IT policy documents",
)
def list_documents(
    rag_service: PolicyRAGService = Depends(get_rag_service),
) -> DocumentsListResponse:
    """Return metadata and chunk counts for all indexed policy documents."""
    rag_service.ensure_loaded()
    docs = [
        DocumentInfo(
            filename=d.filename,
            title=d.title,
            category=d.category,
            chunk_count=d.chunk_count,
            size_bytes=d.size_bytes,
        )
        for d in rag_service.documents
    ]
    return DocumentsListResponse(
        total_documents=len(docs),
        total_chunks=rag_service.total_chunks,
        documents=docs,
    )


@router.post(
    "/ingest",
    response_model=IngestResponse,
    status_code=status.HTTP_200_OK,
    summary="Rebuild the policy document RAG index",
)
def ingest_documents(
    rag_service: PolicyRAGService = Depends(get_rag_service),
) -> IngestResponse:
    """Scan the documents directory and rebuild the persisted RAG index."""
    doc_count, chunk_count = rag_service.ingest_documents()
    return IngestResponse(
        status="indexed",
        documents_indexed=doc_count,
        chunks_indexed=chunk_count,
    )
