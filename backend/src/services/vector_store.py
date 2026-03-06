import logging
import os

import chromadb

from src.config import settings
from src.services.document_processor import TextChunk
from src.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class VectorStore:
    def __init__(self, embedding_service: EmbeddingService):
        os.makedirs(settings.CHROMA_PATH, exist_ok=True)
        self.client = chromadb.PersistentClient(path=settings.CHROMA_PATH)
        self.embedding_service = embedding_service

    def _collection_name(self, session_id: str) -> str:
        clean = session_id.replace("-", "")[:50]
        return f"session_{clean}"

    async def add_chunks(
        self, session_id: str, doc_id: str, chunks: list[TextChunk]
    ) -> None:
        if not chunks:
            return

        collection = self.client.get_or_create_collection(
            name=self._collection_name(session_id),
            metadata={"hnsw:space": "cosine"},
        )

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
        for i in range(0, len(ids), batch_size):
            end = i + batch_size
            collection.add(
                ids=ids[i:end],
                embeddings=embeddings[i:end],
                documents=texts[i:end],
                metadatas=metadatas[i:end],
            )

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

        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )

        if not results["ids"] or not results["ids"][0]:
            return []

        chunks = []
        for i, doc_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i] if results["distances"] else 1.0
            score = 1.0 - distance

            if score < settings.MIN_RELEVANCE_SCORE:
                continue

            chunks.append(
                {
                    "id": doc_id,
                    "text": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "score": score,
                }
            )

        return chunks

    def delete_document(self, session_id: str, doc_id: str) -> None:
        collection_name = self._collection_name(session_id)
        try:
            collection = self.client.get_collection(name=collection_name)
            collection.delete(where={"doc_id": doc_id})
        except Exception:
            pass

    def delete_session(self, session_id: str) -> None:
        collection_name = self._collection_name(session_id)
        try:
            self.client.delete_collection(name=collection_name)
        except Exception:
            pass
