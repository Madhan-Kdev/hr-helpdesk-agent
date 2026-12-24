"""Tests for Phase 2 ChromaDB + Sentence-Transformers RAG pipeline and APIs."""

from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.services.rag_service import (
    PolicyRAGService,
    SentenceTransformerEmbeddingProvider,
    get_rag_service,
)


@pytest.fixture(scope="module")
def shared_embedding_provider() -> SentenceTransformerEmbeddingProvider:
    """Load the sentence-transformer embedding model once per test module."""
    return SentenceTransformerEmbeddingProvider(get_settings().EMBEDDING_MODEL_NAME)


@pytest.fixture
def rag_service(
    tmp_path: Path,
    shared_embedding_provider: SentenceTransformerEmbeddingProvider,
) -> PolicyRAGService:
    """Provide an isolated ChromaDB-backed PolicyRAGService."""
    base_settings = get_settings()
    test_settings = Settings(
        DOCUMENTS_DIR=base_settings.DOCUMENTS_DIR,
        CHROMA_PERSIST_DIR=str(tmp_path / "test_chroma_db"),
        CHROMA_COLLECTION_NAME="test_hr_it_policies",
        EMBEDDING_MODEL_NAME=base_settings.EMBEDDING_MODEL_NAME,
        GROQ_API_KEY="",
    )
    service = PolicyRAGService(
        settings=test_settings,
        embedding_provider=shared_embedding_provider,
    )
    service.ingest_documents()
    return service


@pytest.fixture
def client(rag_service: PolicyRAGService) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated ChromaDB RAG service."""
    test_settings = rag_service.settings
    app.dependency_overrides[get_rag_service] = lambda: rag_service
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_embedding_generation(
    shared_embedding_provider: SentenceTransformerEmbeddingProvider,
) -> None:
    """Sentence-transformer provider generates normalized 384-d embeddings."""
    vectors = shared_embedding_provider.embed_texts(["Annual leave carry-over rules"])
    assert len(vectors) == 1
    assert len(vectors[0]) == 384


def test_vector_insertion_and_repeated_ingestion_no_duplicates(
    rag_service: PolicyRAGService,
) -> None:
    """Repeated ingestion upserts deterministically without creating duplicates."""
    first_docs, first_chunks = rag_service.ingest_documents()
    second_docs, second_chunks = rag_service.ingest_documents()
    assert first_docs >= 4
    assert first_chunks > 0
    assert second_docs == first_docs
    assert second_chunks == first_chunks
    assert rag_service.total_chunks == first_chunks


def test_persistent_index_reopening(
    tmp_path: Path,
    shared_embedding_provider: SentenceTransformerEmbeddingProvider,
) -> None:
    """A new PolicyRAGService instance reopens persisted ChromaDB vectors and metadata."""
    base_settings = get_settings()
    persist_dir = str(tmp_path / "persist_reopen_db")
    cfg = Settings(
        DOCUMENTS_DIR=base_settings.DOCUMENTS_DIR,
        CHROMA_PERSIST_DIR=persist_dir,
        CHROMA_COLLECTION_NAME="reopen_test_collection",
        EMBEDDING_MODEL_NAME=base_settings.EMBEDDING_MODEL_NAME,
        GROQ_API_KEY="",
    )
    writer = PolicyRAGService(settings=cfg, embedding_provider=shared_embedding_provider)
    docs_count, chunks_count = writer.ingest_documents()

    reader = PolicyRAGService(settings=cfg, embedding_provider=shared_embedding_provider)
    reader.ensure_loaded()
    assert len(reader.documents) == docs_count
    assert reader.total_chunks == chunks_count
    results = reader.retrieve("How do I report a suspicious phishing message?")
    assert len(results) >= 1
    assert results[0].chunk.source == "it_security_and_password_policy.md"


def test_semantic_retrieval_paraphrased_query(rag_service: PolicyRAGService) -> None:
    """Semantic search matches paraphrased HR/IT questions lacking exact keywords."""
    results = rag_service.retrieve(
        "How many vacation days roll over into next year?"
    )
    assert len(results) >= 1
    top = results[0]
    assert top.chunk.source == "hr_leave_policy.md"
    assert top.chunk.title
    assert top.chunk.section
    assert top.chunk.chunk_id.startswith("hr_leave_policy.md::")


def test_list_documents(client: TestClient) -> None:
    """GET /api/v1/documents/ lists all sample policy files and chunk counts."""
    response = client.get("/api/v1/documents/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total_documents"] >= 4
    assert payload["total_chunks"] > 0
    filenames = {doc["filename"] for doc in payload["documents"]}
    assert "hr_leave_policy.md" in filenames
    assert "it_vpn_access_policy.md" in filenames


def test_ingest_documents(client: TestClient) -> None:
    """POST /api/v1/documents/ingest rebuilds the ChromaDB index cleanly."""
    response = client.post("/api/v1/documents/ingest")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "indexed"
    assert payload["documents_indexed"] >= 4
    assert payload["chunks_indexed"] > 0


def test_chat_retrieves_hr_leave_policy_without_groq(client: TestClient) -> None:
    """POST /api/v1/chat/ returns cited HR leave policy excerpt in retrieval_only mode."""
    response = client.post(
        "/api/v1/chat/",
        json={"question": "What is the annual leave carry-over policy?"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "retrieval_only"
    assert payload["model"] is None
    assert len(payload["sources"]) >= 1
    assert payload["sources"][0]["source"] == "hr_leave_policy.md"
    assert "5 unused annual leave days" in payload["answer"]


def test_chat_uses_groq_when_configured(rag_service: PolicyRAGService) -> None:
    """POST /api/v1/chat/ calls Groq OpenAI-compatible API when GROQ_API_KEY is set."""
    groq_settings = rag_service.settings.model_copy(
        update={
            "GROQ_API_KEY": "gsk_test_fake_key_12345",
            "GROQ_MODEL": "llama-3.3-70b-versatile",
        }
    )
    app.dependency_overrides[get_rag_service] = lambda: rag_service
    app.dependency_overrides[get_settings] = lambda: groq_settings

    mock_http_response = MagicMock()
    mock_http_response.raise_for_status.return_value = None
    mock_http_response.json.return_value = {
        "choices": [
            {"message": {"content": "You can carry over up to 5 unused days [1]."}}
        ]
    }

    try:
        with patch("app.services.llm_service.httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__.return_value.post.return_value = (
                mock_http_response
            )
            client = TestClient(app)
            response = client.post(
                "/api/v1/chat/",
                json={"question": "How many annual leave days can I carry over?"},
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload["mode"] == "groq"
        assert payload["model"] == "llama-3.3-70b-versatile"
        assert "5 unused days" in payload["answer"]
        assert "gsk_test_fake_key_12345" not in response.text
    finally:
        app.dependency_overrides.clear()


def test_chat_no_match_returns_honest_message(client: TestClient) -> None:
    """POST /api/v1/chat/ responds with no_match when no policy chunk is relevant."""
    response = client.post(
        "/api/v1/chat/",
        json={"question": "zzzzquantum banana astrophysics xylophone"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "no_match"
    assert payload["sources"] == []


def test_chat_rejects_empty_question(client: TestClient) -> None:
    """POST /api/v1/chat/ validates minimum question length."""
    response = client.post("/api/v1/chat/", json={"question": "a"})
    assert response.status_code == 422
