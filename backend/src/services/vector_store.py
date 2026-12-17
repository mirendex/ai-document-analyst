import hashlib
import logging
import math
import os
import re
from collections import OrderedDict

os.environ.setdefault("ANONYMIZED_TELEMETRY", "FALSE")
os.environ.setdefault("CHROMA_OTEL_GRANULARITY", "none")

import anyio
import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.telemetry.product import posthog as chroma_posthog

from src.config import settings
from src.services.document_processor import TextChunk
from src.services.embedding_service import EmbeddingService
from src.services.lexical import Bm25Index, tokenize

logger = logging.getLogger(__name__)

# Tokens as the original vector-only search split them.
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
# Reciprocal rank fusion constant; 60 is the value from the original paper.
_RRF_K = 60
# Keyword indexes kept in memory, one per recently searched session.
_LEXICAL_CACHE_SIZE = 16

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
            self._forget_lexical(collection_name)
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
        self._forget_lexical(collection_name)

    async def query(
        self,
        session_id: str,
        query_text: str,
        n_results: int = 5,
    ) -> list[dict]:
        """Hybrid search: vector search first, BM25 keyword search as backup.

        Vector search alone misses short definitions inside long mixed chunks
        (glossaries, tables). Each search brings SEARCH_CANDIDATES candidates.
        With real embeddings the original vector-only answer is kept as is and
        keyword hits only fill the slots it leaves empty; with local hash
        embeddings the two rankings are fused by reciprocal rank, since those
        vectors carry little meaning.
        """
        collection_name = self._collection_name(session_id)

        try:
            collection = self.client.get_collection(name=collection_name)
        except Exception:
            return []

        query_embedding = await self.embedding_service.embed_query(query_text)
        pool = max(settings.SEARCH_CANDIDATES, n_results)

        def _search():
            total = collection.count()
            if not total:
                return None, None, []
            vector = collection.query(
                query_embeddings=[query_embedding],
                n_results=min(pool, total),
                include=["documents", "metadatas", "distances"],
            )
            # The original search asked the index for exactly n results; asking
            # for more can return a slightly different top n, so ask the same way.
            exact = None
            if self.embedding_service.uses_remote_embeddings:
                exact = collection.query(
                    query_embeddings=[query_embedding],
                    n_results=min(n_results, total),
                    include=["documents", "metadatas", "distances"],
                )
            return (
                vector,
                exact,
                self._lexical_candidates(collection_name, collection, total, query_text, pool),
            )

        try:
            results, exact, lexical = await anyio.to_thread.run_sync(_search)
        except Exception as exc:
            if self._is_dimension_mismatch(exc):
                raise EmbeddingDimensionMismatchError(
                    "This session was indexed with a different embedding model"
                ) from exc
            raise

        if not results or not results["ids"] or not results["ids"][0]:
            return []

        query_tokens = set(tokenize(query_text))
        candidates: dict[str, dict] = {}
        for rank, doc_id in enumerate(results["ids"][0], 1):
            distance = results["distances"][0][rank - 1] if results["distances"] else 1.0
            text = results["documents"][0][rank - 1]
            candidates[doc_id] = {
                "id": doc_id,
                "text": text,
                "metadata": results["metadatas"][0][rank - 1],
                "score": 1.0 - distance,
                "vector_rank": rank,
                "keyword_rank": None,
                "coverage": 0.0,
                "keyword_score": self._keyword_score(query_tokens, text),
            }

        keyword_only = []
        for rank, hit in enumerate(lexical, 1):
            candidate = candidates.get(hit["id"])
            if candidate is None:
                candidate = {
                    "id": hit["id"],
                    "text": hit["text"],
                    "metadata": hit["metadata"],
                    "score": None,
                    "vector_rank": None,
                    "keyword_score": self._keyword_score(query_tokens, hit["text"]),
                }
                candidates[hit["id"]] = candidate
                keyword_only.append(candidate)
            candidate["keyword_rank"] = rank
            candidate["coverage"] = hit["coverage"]

        if keyword_only:
            # Score keyword-only hits by the same cosine similarity, so the
            # score shown with a source means one thing whichever search found it.
            ids = [candidate["id"] for candidate in keyword_only]
            stored = await anyio.to_thread.run_sync(
                lambda: collection.get(ids=ids, include=["embeddings"])
            )
            by_id = dict(zip(stored["ids"], stored["embeddings"], strict=True))
            for candidate in keyword_only:
                candidate["score"] = self._cosine(query_embedding, by_id[candidate["id"]])

        ranked = sorted(candidates.values(), key=self._fused_score, reverse=True)

        if not self.embedding_service.uses_remote_embeddings:
            return [self._to_public_chunk(candidate) for candidate in ranked[:n_results]]

        # With real embeddings the original vector search decides: its answer
        # (top n by vector, reordered by keyword overlap, cut by the relevance
        # threshold or the fallback) is kept unchanged and in the same order.
        # Keyword hits only take the slots it leaves empty, so a page the vector
        # search found never moves down or drops out.
        vector_top = [
            {
                "id": doc_id,
                "text": exact["documents"][0][i],
                "metadata": exact["metadatas"][0][i],
                "score": 1.0 - (exact["distances"][0][i] if exact["distances"] else 1.0),
                "keyword_score": self._keyword_score(query_tokens, exact["documents"][0][i]),
                "legacy_keyword_score": self._legacy_keyword_score(
                    query_text, exact["documents"][0][i]
                ),
            }
            for i, doc_id in enumerate(exact["ids"][0])
        ]
        vector_top.sort(
            key=lambda item: (item["legacy_keyword_score"], item["score"]), reverse=True
        )
        base = [c for c in vector_top if c["score"] >= settings.MIN_RELEVANCE_SCORE]
        if not base:
            base = self._fallback_candidates(vector_top, n_results)
            if base:
                logger.info(
                    "No chunks reached relevance threshold %.2f for query %r; using %d fallback chunk(s)",
                    settings.MIN_RELEVANCE_SCORE,
                    query_text,
                    len(base),
                )
        taken = {c["id"] for c in base}
        rescue = sorted(
            (
                c
                for c in candidates.values()
                if c["id"] not in taken
                and c["keyword_rank"] is not None
                and c["keyword_rank"] <= n_results
                and c["coverage"] >= settings.KEYWORD_MIN_COVERAGE
            ),
            key=lambda item: item["keyword_rank"],
        )
        return [self._to_public_chunk(c) for c in (base + rescue)[:n_results]]

    @staticmethod
    def _legacy_keyword_score(query_text: str, text: str) -> int:
        """Keyword overlap exactly as the original vector-only search counted it."""
        query_tokens = {token for token in _TOKEN_RE.findall(query_text.lower()) if len(token) > 2}
        text_lower = text.lower()
        return sum(1 for token in query_tokens if token in text_lower)

    @staticmethod
    def _fused_score(candidate: dict) -> float:
        return sum(
            1 / (_RRF_K + rank)
            for rank in (candidate["vector_rank"], candidate["keyword_rank"])
            if rank is not None
        )

    @staticmethod
    def _cosine(a: list[float], b) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(float(y) * float(y) for y in b))
        return dot / norm if norm else 0.0

    def _lexical_cache(self) -> OrderedDict:
        # Not set in __init__ only: tests build stores with __new__.
        cache = self.__dict__.get("_lexical")
        if cache is None:
            cache = self.__dict__["_lexical"] = OrderedDict()
        return cache

    def _forget_lexical(self, collection_name: str) -> None:
        self._lexical_cache().pop(collection_name, None)

    def _lexical_candidates(
        self, collection_name: str, collection, total: int, query_text: str, top_k: int
    ) -> list[dict]:
        """BM25 over every chunk of the session; the index is built once per change."""
        cache = self._lexical_cache()
        entry = cache.get(collection_name)
        if entry is None or entry[0] != total:
            stored = collection.get(include=["documents", "metadatas"])
            entry = (
                total,
                stored["ids"],
                stored["documents"],
                stored["metadatas"],
                Bm25Index(stored["documents"]),
            )
            cache[collection_name] = entry
        cache.move_to_end(collection_name)
        while len(cache) > _LEXICAL_CACHE_SIZE:
            cache.popitem(last=False)

        _, ids, documents, metadatas, index = entry
        return [
            {"id": ids[i], "text": documents[i], "metadata": metadatas[i], "coverage": coverage}
            for i, _score, coverage in index.search(query_text, top_k)
        ]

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
    def _keyword_score(query_tokens: set[str], text: str) -> int:
        """How many of the question's words the chunk contains."""
        if not query_tokens:
            return 0
        return len(query_tokens & set(tokenize(text)))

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
            self._forget_lexical(collection_name)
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
            self._forget_lexical(collection_name)
            self.client.delete_collection(name=collection_name)
        except Exception:
            logger.warning(
                "Failed to delete collection=%s", collection_name, exc_info=True
            )
