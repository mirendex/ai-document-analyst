import hashlib
import logging
import os
import re

os.environ.setdefault("ANONYMIZED_TELEMETRY", "FALSE")
os.environ.setdefault("CHROMA_OTEL_GRANULARITY", "none")

import anyio
import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.telemetry.product import posthog as chroma_posthog

from src.config import settings
from src.services.document_processor import TextChunk
from src.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

chroma_posthog.posthog.disabled = True
chroma_posthog.posthog.capture = lambda *args, **kwargs: None


class EmbeddingDimensionMismatchError(RuntimeError):
    """The session was indexed with an embedding model of another dimension."""


class VectorStore:
    def __init__(self, embedding_service: EmbeddingService, client=None):
        chroma_settings = ChromaSettings(anonymized_telemetry=False)

        if client is not None:
            # Injected client, e.g. an in-memory one for evals and tests.
            self.client = client
        elif settings.CHROMA_HOST:
            self.client = chromadb.HttpClient(
                host=settings.CHROMA_HOST,
                port=settings.CHROMA_PORT,
                ssl=settings.CHROMA_SSL,
                settings=chroma_settings,
            )
        else:
            os.makedirs(settings.CHROMA_PATH, exist_ok=True)
            self.client = chromadb.PersistentClient(
                path=settings.CHROMA_PATH,
                settings=chroma_settings,
            )

        self.embedding_service = embedding_service

    def _collection_name(self, session_id: str) -> str:
        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]
        return f"session_{digest}"

    async def add_chunks(
        self, session_id: str, doc_id: str, chunks: list[TextChunk]
    ) -> None:
        if not chunks:
            return

        collection_name = self._collection_name(session_id)
        collection = self._get_or_create_collection(collection_name)

        texts = [c.text for c in chunks]
        embeddings = await self.embedding_service.embed_texts(texts)

        ids = [f"{doc_id}_{c.chunk_index}" for c in chunks]
        metadatas = [
            {
                "doc_id": doc_id,
                "filename": c.filename,
                "page_number": c.page_number,
                "chunk_index": c.chunk_index,
            }
            for c in chunks
        ]

        batch_size = 100

        def _add_all() -> None:
            for i in range(0, len(ids), batch_size):
                end = i + batch_size
                collection.add(
                    ids=ids[i:end],
                    embeddings=embeddings[i:end],
                    documents=texts[i:end],
                    metadatas=metadatas[i:end],
                )

        try:
            # Chroma's client is synchronous; keep it off the event loop.
            await anyio.to_thread.run_sync(_add_all)
        except Exception as exc:
            if not self._is_dimension_mismatch(exc):
                raise
            # Do not drop the collection: it holds the other documents of this
            # session. Leave the data as is and let the caller report the problem.
            logger.warning(
                "Collection %s was indexed with another embedding dimension", collection_name
            )
            raise EmbeddingDimensionMismatchError(
                "This session was indexed with a different embedding model"
            ) from exc

    async def query(
        self,
        session_id: str,
        query_text: str,
        n_results: int = 5,
    ) -> list[dict]:
        collection_name = self._collection_name(session_id)

        try:
            collection = self.client.get_collection(name=collection_name)
        except Exception:
            return []

        query_embedding = await self.embedding_service.embed_query(query_text)

        def _query():
            return collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                include=["documents", "metadatas", "distances"],
            )

        try:
            results = await anyio.to_thread.run_sync(_query)
        except Exception as exc:
            if self._is_dimension_mismatch(exc):
                raise EmbeddingDimensionMismatchError(
                    "This session was indexed with a different embedding model"
                ) from exc
            raise

        if not results["ids"] or not results["ids"][0]:
            return []

        candidates = []
        for i, doc_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i] if results["distances"] else 1.0
            score = 1.0 - distance
            text = results["documents"][0][i]
            metadata = results["metadatas"][0][i]
            candidates.append(
                {
                    "id": doc_id,
                    "text": text,
                    "metadata": metadata,
                    "score": score,
                    "keyword_score": self._keyword_score(query_text, text),
                }
            )

        candidates.sort(
            key=lambda item: (item["keyword_score"], item["score"]),
            reverse=True,
        )

        if not self.embedding_service.uses_remote_embeddings:
            return [self._to_public_chunk(candidate) for candidate in candidates[:n_results]]

        chunks = [
            self._to_public_chunk(candidate)
            for candidate in candidates
            if candidate["score"] >= settings.MIN_RELEVANCE_SCORE
        ]

        if chunks:
            return chunks

        fallback_candidates = self._fallback_candidates(candidates, n_results)
        if fallback_candidates:
            logger.info(
                "No chunks reached relevance threshold %.2f for query %r; using %d fallback chunk(s)",
                settings.MIN_RELEVANCE_SCORE,
                query_text,
                len(fallback_candidates),
            )
            return [self._to_public_chunk(candidate) for candidate in fallback_candidates]

        return []

    @staticmethod
    def _to_public_chunk(candidate: dict) -> dict:
        return {
            "id": candidate["id"],
            "text": candidate["text"],
            "metadata": candidate["metadata"],
            "score": candidate["score"],
        }

    def _get_or_create_collection(self, collection_name: str):
        return self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @staticmethod
    def _keyword_score(query_text: str, text: str) -> int:
        query_tokens = {token for token in _TOKEN_RE.findall(query_text.lower()) if len(token) > 2}
        if not query_tokens:
            return 0
        text_lower = text.lower()
        return sum(1 for token in query_tokens if token in text_lower)

    @staticmethod
    def _fallback_candidates(candidates: list[dict], n_results: int) -> list[dict]:
        if not candidates:
            return []

        best_score = max(candidate["score"] for candidate in candidates)
        adaptive_threshold = max(best_score - 0.12, 0.18)
        fallback = [
            candidate
            for candidate in candidates
            if candidate["score"] >= adaptive_threshold or candidate["keyword_score"] > 0
        ]

        if not fallback and best_score > 0.12:
            fallback = candidates[:1]

        return fallback[:n_results]

    @staticmethod
    def _is_dimension_mismatch(exc: Exception) -> bool:
        message = str(exc).lower()
        return "dimension" in message and "match" in message

    def delete_document(self, session_id: str, doc_id: str) -> None:
        collection_name = self._collection_name(session_id)
        try:
            collection = self.client.get_collection(name=collection_name)
            collection.delete(where={"doc_id": doc_id})
        except Exception:
            logger.warning(
                "Failed to delete vectors for doc_id=%s in collection=%s",
                doc_id,
                collection_name,
                exc_info=True,
            )

    def delete_session(self, session_id: str) -> None:
        collection_name = self._collection_name(session_id)
        try:
            self.client.delete_collection(name=collection_name)
        except Exception:
            logger.warning(
                "Failed to delete collection=%s", collection_name, exc_info=True
            )
