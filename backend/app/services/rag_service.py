"""Persistent ChromaDB + Sentence-Transformers semantic RAG service.

Implements heading-aware policy document chunking, dense semantic embedding
generation via ``sentence-transformers`` (default ``all-MiniLM-L6-v2``),
persistent vector storage in ChromaDB, duplicate-safe re-ingestion, and
metadata-preserving similarity retrieval.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol

import chromadb
from chromadb.api.models.Collection import Collection

from app.core.config import Settings, get_settings

SUPPORTED_EXTENSIONS = {".md", ".txt"}


class EmbeddingProvider(Protocol):
    """Protocol for dense text embedding backends."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embedding vectors for a batch of texts."""
        ...

    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized embedding vector for a single query."""
        ...


class SentenceTransformerEmbeddingProvider:
    """Lazy-loaded sentence-transformers embedding provider."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


def _infer_category(filename: str) -> str:
    lower = filename.lower()
    if lower.startswith("hr_") or "leave" in lower or "remote" in lower:
        return "HR"
    if (
        lower.startswith("it_")
        or "vpn" in lower
        or "security" in lower
        or "password" in lower
    ):
        return "IT"
    return "General"


def _extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def _chunk_markdown(
    text: str,
    source: str,
    title: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list["PolicyChunk"]:
    """Split markdown text into heading-aware overlapping chunks."""
    sections: list[tuple[str, str]] = []
    current_section = "Overview"
    buffer: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            if buffer:
                content = "\n".join(buffer).strip()
                if content:
                    sections.append((current_section, content))
                buffer = []
            current_section = stripped[3:].strip()
        elif stripped.startswith("# "):
            continue
        else:
            buffer.append(line)

    if buffer:
        content = "\n".join(buffer).strip()
        if content:
            sections.append((current_section, content))

    chunks: list[PolicyChunk] = []
    step = max(1, chunk_size - chunk_overlap)

    for section_name, section_text in sections:
        if len(section_text) <= chunk_size:
            chunk_id = f"{source}::{len(chunks)}"
            chunks.append(
                PolicyChunk(
                    chunk_id=chunk_id,
                    source=source,
                    title=title,
                    section=section_name,
                    text=section_text,
                )
            )
            continue

        start = 0
        while start < len(section_text):
            piece = section_text[start : start + chunk_size].strip()
            if piece:
                chunk_id = f"{source}::{len(chunks)}"
                chunks.append(
                    PolicyChunk(
                        chunk_id=chunk_id,
                        source=source,
                        title=title,
                        section=section_name,
                        text=piece,
                    )
                )
            if start + chunk_size >= len(section_text):
                break
            start += step

    return chunks


@dataclass
class PolicyChunk:
    """Single chunk of a policy document."""

    chunk_id: str
    source: str
    title: str
    section: str
    text: str


@dataclass
class IndexedDocument:
    """Metadata summary for an indexed policy file."""

    filename: str
    title: str
    category: str
    chunk_count: int
    size_bytes: int


@dataclass
class RetrievedChunk:
    """Chunk paired with its cosine similarity score."""

    chunk: PolicyChunk
    score: float


class PolicyRAGService:
    """ChromaDB-backed persistent semantic RAG service for HR/IT policy docs."""

    def __init__(
        self,
        settings: Settings | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedding_provider: EmbeddingProvider = (
            embedding_provider
            or SentenceTransformerEmbeddingProvider(self.settings.EMBEDDING_MODEL_NAME)
        )
        self._client: chromadb.PersistentClient | None = None
        self._collection: Collection | None = None
        self.documents: list[IndexedDocument] = []
        self._total_chunks: int = 0
        self._loaded = False

    def _documents_path(self) -> Path:
        return Path(self.settings.DOCUMENTS_DIR)

    def _persist_path(self) -> Path:
        return Path(self.settings.CHROMA_PERSIST_DIR)

    def _get_collection(self) -> Collection:
        if self._collection is None:
            persist_dir = self._persist_path()
            persist_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(persist_dir))
            self._collection = self._client.get_or_create_collection(
                name=self.settings.CHROMA_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    @property
    def total_chunks(self) -> int:
        """Return total number of indexed chunks in the ChromaDB collection."""
        return self._total_chunks

    def _sync_document_summaries(self, collection: Collection) -> None:
        """Rebuild document summary metadata from the persisted ChromaDB collection."""
        count = collection.count()
        self._total_chunks = count
        if count == 0:
            self.documents = []
            return

        result = collection.get(include=["metadatas"])
        metadatas = result.get("metadatas") or []

        chunk_counts: Counter[str] = Counter()
        doc_meta: dict[str, dict] = {}
        for meta in metadatas:
            if not meta:
                continue
            source = str(meta.get("source", ""))
            if not source:
                continue
            chunk_counts[source] += 1
            if source not in doc_meta:
                doc_meta[source] = meta

        self.documents = [
            IndexedDocument(
                filename=source,
                title=str(doc_meta[source].get("title", source)),
                category=str(doc_meta[source].get("category", _infer_category(source))),
                chunk_count=chunk_counts[source],
                size_bytes=int(doc_meta[source].get("size_bytes", 0)),
            )
            for source in sorted(doc_meta.keys())
        ]

    def ensure_loaded(self) -> None:
        """Reopen persisted ChromaDB collection, or ingest documents if empty."""
        if self._loaded:
            return
        collection = self._get_collection()
        if collection.count() > 0:
            self._sync_document_summaries(collection)
            self._loaded = True
            return
        self.ingest_documents()

    def _iter_policy_files(self, docs_dir: Path) -> Iterable[Path]:
        if not docs_dir.exists():
            return []
        return [
            p
            for p in sorted(docs_dir.iterdir())
            if p.is_file()
            and p.suffix.lower() in SUPPORTED_EXTENSIONS
            and p.name.lower() != "readme.md"
        ]

    def ingest_documents(self) -> tuple[int, int]:
        """Scan DOCUMENTS_DIR, embed chunks, and upsert into ChromaDB without duplicates."""
        docs_dir = self._documents_path()
        collection = self._get_collection()

        all_ids: list[str] = []
        all_texts: list[str] = []
        all_embed_inputs: list[str] = []
        all_metadatas: list[dict[str, str | int]] = []
        doc_summaries: list[IndexedDocument] = []

        for file_path in self._iter_policy_files(docs_dir):
            text = file_path.read_text(encoding="utf-8").strip()
            if not text:
                continue
            title = _extract_title(text, file_path.stem.replace("_", " ").title())
            category = _infer_category(file_path.name)
            size_bytes = file_path.stat().st_size

            file_chunks = _chunk_markdown(
                text=text,
                source=file_path.name,
                title=title,
                chunk_size=self.settings.RAG_CHUNK_SIZE,
                chunk_overlap=self.settings.RAG_CHUNK_OVERLAP,
            )
            if not file_chunks:
                continue

            doc_summaries.append(
                IndexedDocument(
                    filename=file_path.name,
                    title=title,
                    category=category,
                    chunk_count=len(file_chunks),
                    size_bytes=size_bytes,
                )
            )

            for chunk in file_chunks:
                all_ids.append(chunk.chunk_id)
                all_texts.append(chunk.text)
                # Include title and section in the embedded text for stronger semantic recall.
                all_embed_inputs.append(f"{chunk.title} - {chunk.section}\n{chunk.text}")
                all_metadatas.append(
                    {
                        "chunk_id": chunk.chunk_id,
                        "source": chunk.source,
                        "title": chunk.title,
                        "section": chunk.section,
                        "category": category,
                        "size_bytes": size_bytes,
                    }
                )

        # Remove stale records from previously ingested/deleted/modified files.
        existing = collection.get(include=[])
        existing_ids = set(existing.get("ids") or [])
        stale_ids = sorted(existing_ids - set(all_ids))
        if stale_ids:
            collection.delete(ids=stale_ids)

        if all_ids:
            embeddings = self.embedding_provider.embed_texts(all_embed_inputs)
            collection.upsert(
                ids=all_ids,
                embeddings=embeddings,
                documents=all_texts,
                metadatas=all_metadatas,
            )

        self.documents = doc_summaries
        self._total_chunks = collection.count()
        self._loaded = True
        return len(doc_summaries), self._total_chunks

    def retrieve(self, query: str, top_k: int | None = None) -> list[RetrievedChunk]:
        """Retrieve semantically similar policy chunks above RAG_MIN_SCORE."""
        self.ensure_loaded()
        collection = self._get_collection()
        total = collection.count()
        if total == 0 or not query.strip():
            return []

        limit = min(top_k if top_k is not None else self.settings.RAG_TOP_K, total)
        query_embedding = self.embedding_provider.embed_query(query.strip())

        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=limit,
            include=["documents", "metadatas", "distances"],
        )

        ids = (results.get("ids") or [[]])[0]
        documents = (results.get("documents") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        scored: list[RetrievedChunk] = []
        for chunk_id, doc_text, meta, distance in zip(ids, documents, metadatas, distances):
            # Chroma cosine space returns distance in [0, 2]; convert to similarity in [-1, 1].
            similarity = max(0.0, 1.0 - float(distance))
            if similarity >= self.settings.RAG_MIN_SCORE:
                m = meta or {}
                scored.append(
                    RetrievedChunk(
                        chunk=PolicyChunk(
                            chunk_id=str(m.get("chunk_id", chunk_id)),
                            source=str(m.get("source", "")),
                            title=str(m.get("title", "")),
                            section=str(m.get("section", "Overview")),
                            text=str(doc_text or ""),
                        ),
                        score=round(similarity, 4),
                    )
                )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored


_rag_service: PolicyRAGService | None = None


def get_rag_service() -> PolicyRAGService:
    """Return the shared PolicyRAGService instance."""
    global _rag_service
    if _rag_service is None:
        _rag_service = PolicyRAGService()
    return _rag_service
