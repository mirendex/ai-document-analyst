from unittest.mock import AsyncMock, MagicMock

import chromadb
import pytest

from src.services.document_processor import TextChunk
from src.services.embedding_service import EmbeddingService
from src.services.vector_store import VectorStore


def make_chunks(
    n: int, doc_id: str = "doc-1", filename: str = "report.pdf"
) -> list[TextChunk]:
    return [
        TextChunk(
            text=f"Chunk number {i} with some content here.",
            page_number=(i % 3) + 1,
            filename=filename,
            chunk_index=i,
        )
        for i in range(n)
    ]


def make_vector_store(n_dims: int = 8) -> tuple[VectorStore, MagicMock]:
    svc = MagicMock(spec=EmbeddingService)

    def fake_embed(texts):
        import random
        vecs = [[random.uniform(-1, 1) for _ in range(n_dims)] for _ in texts]
        return vecs

    svc.embed_texts = AsyncMock(side_effect=lambda texts: fake_embed(texts))
    svc.embed_query = AsyncMock(side_effect=lambda text: fake_embed([text])[0])

    store = VectorStore.__new__(VectorStore)
    store.client = chromadb.EphemeralClient()
    store.embedding_service = svc
    return store, svc


@pytest.mark.asyncio
class TestVectorStoreAddAndQuery:
    async def test_add_chunks_calls_embed_texts(self):
        store, svc = make_vector_store()
        chunks = make_chunks(3)
        await store.add_chunks("add-chunks-session", "doc-1", chunks)
        svc.embed_texts.assert_called_once()
        args = svc.embed_texts.call_args[0][0]
        assert len(args) == 3

    async def test_add_empty_chunks_does_nothing(self):
        store, svc = make_vector_store()
        await store.add_chunks("s1", "doc-1", [])
        svc.embed_texts.assert_not_called()

    async def test_collection_name_is_deterministic(self):
        store, _ = make_vector_store()
        assert store._collection_name("abc") == store._collection_name("abc")

    async def test_collection_name_strips_dashes(self):
        store, _ = make_vector_store()
        name = store._collection_name("a-b-c-d")
        assert "-" not in name

    async def test_collection_name_does_not_collide_across_similar_ids(self):
        store, _ = make_vector_store()
        assert store._collection_name("abcd") != store._collection_name("a-b-c-d")

    async def test_query_empty_session_returns_empty(self):
        store, _ = make_vector_store()
        results = await store.query("no-such-session", "some question")
        assert results == []

    async def test_add_then_query_returns_results(self, monkeypatch):
        import src.config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", 0.0)

        store, svc = make_vector_store()
        chunks = make_chunks(5)
        await store.add_chunks("query-results-session", "doc-1", chunks)

        svc.embed_query = AsyncMock(return_value=[0.5] * 8)
        store.embedding_service.embed_query = svc.embed_query

        results = await store.query("query-results-session", "what is chunk 1?", n_results=3)

        assert isinstance(results, list)
        for r in results:
            assert "text" in r
            assert "metadata" in r
            assert "score" in r
            assert r["metadata"]["doc_id"] == "doc-1"

    async def test_query_result_has_correct_metadata_fields(self, monkeypatch):
        import src.config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", 0.0)

        store, svc = make_vector_store()
        chunks = make_chunks(2)
        await store.add_chunks("metadata-session", "doc-x", chunks)

        svc.embed_query = AsyncMock(return_value=[0.1] * 8)
        store.embedding_service.embed_query = svc.embed_query

        results = await store.query("metadata-session", "anything", n_results=5)

        for r in results:
            meta = r["metadata"]
            assert "doc_id" in meta
            assert "filename" in meta
            assert "page_number" in meta
            assert "chunk_index" in meta

    async def test_query_uses_fallback_when_threshold_filters_everything(self, monkeypatch):
        import src.config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", 0.95)

        store, svc = make_vector_store()
        svc.uses_remote_embeddings = True
        chunks = make_chunks(3)
        await store.add_chunks("fallback-threshold-session", "doc-1", chunks)

        svc.embed_query = AsyncMock(return_value=[0.1] * 8)
        store.embedding_service.embed_query = svc.embed_query

        results = await store.query("fallback-threshold-session", "chunk content", n_results=2)

        assert len(results) >= 1
        assert results[0]["metadata"]["doc_id"] == "doc-1"

    async def test_dimension_change_keeps_existing_documents(self):
        from src.services.vector_store import EmbeddingDimensionMismatchError

        store, svc = make_vector_store(n_dims=256)
        session_id = "dimension-change-session"
        await store.add_chunks(session_id, "doc-old", make_chunks(1))

        svc.embed_texts = AsyncMock(
            side_effect=lambda texts: [[0.1] * 1536 for _ in texts]
        )
        store.embedding_service = svc

        with pytest.raises(EmbeddingDimensionMismatchError):
            await store.add_chunks(session_id, "doc-new", make_chunks(2, doc_id="doc-new"))

        col = store.client.get_collection(store._collection_name(session_id))
        assert len(col.get(where={"doc_id": "doc-old"})["ids"]) == 1
        assert col.get(where={"doc_id": "doc-new"})["ids"] == []

    async def test_query_with_other_dimension_raises_clear_error(self):
        from src.services.vector_store import EmbeddingDimensionMismatchError

        store, _svc = make_vector_store(n_dims=8)
        await store.add_chunks("query-dim-session", "doc-1", make_chunks(2))
        store.embedding_service.embed_query = AsyncMock(return_value=[0.1] * 16)

        with pytest.raises(EmbeddingDimensionMismatchError):
            await store.query("query-dim-session", "chunk")


@pytest.mark.asyncio
class TestVectorStoreDelete:
    async def test_delete_document_removes_its_chunks(self):
        store, _svc = make_vector_store()
        session_id = "delete-document-session"
        await store.add_chunks(session_id, "doc-A", make_chunks(3, doc_id="doc-A"))
        await store.add_chunks(session_id, "doc-B", make_chunks(3, doc_id="doc-B"))

        store.delete_document(session_id, "doc-A")

        col = store.client.get_collection(store._collection_name(session_id))
        remaining = col.get(where={"doc_id": "doc-A"})
        assert remaining["ids"] == []

        kept = col.get(where={"doc_id": "doc-B"})
        assert len(kept["ids"]) == 3

    async def test_delete_session_removes_collection(self):
        store, _ = make_vector_store()
        session_id = "delete-session-session"
        await store.add_chunks(session_id, "doc-1", make_chunks(2))
        store.delete_session(session_id)

        with pytest.raises(Exception):
            store.client.get_collection(store._collection_name(session_id))

    async def test_delete_nonexistent_document_does_not_raise(self):
        store, _ = make_vector_store()
        store.delete_document("ghost-session", "ghost-doc")

    async def test_delete_nonexistent_session_does_not_raise(self):
        store, _ = make_vector_store()
        store.delete_session("ghost-session")

    async def test_fallback_candidates_uses_highest_score_as_baseline(self):
        from src.services.vector_store import VectorStore

        candidates = [
            {"score": 0.15, "keyword_score": 5, "id": "keyword-match-low-score"},
            {"score": 0.9, "keyword_score": 0, "id": "true-best-score"},
            {"score": 0.5, "keyword_score": 0, "id": "mediocre-irrelevant"},
        ]
        candidates.sort(key=lambda item: (item["keyword_score"], item["score"]), reverse=True)

        fallback = VectorStore._fallback_candidates(candidates, n_results=5)
        fallback_ids = {c["id"] for c in fallback}

        assert "true-best-score" in fallback_ids
        assert "keyword-match-low-score" in fallback_ids
        assert "mediocre-irrelevant" not in fallback_ids

    async def test_add_batching_over_100_chunks(self, monkeypatch):
        import src.config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", 0.0)

        store, svc = make_vector_store()
        svc.embed_texts = AsyncMock(
            side_effect=lambda texts: [[0.1] * 8 for _ in texts]
        )
        store.embedding_service = svc
        chunks = make_chunks(150)
        await store.add_chunks("batching-session", "doc-big", chunks)

        svc.embed_query = AsyncMock(return_value=[0.1] * 8)
        store.embedding_service.embed_query = svc.embed_query
        results = await store.query("batching-session", "test", n_results=10)

        assert len(results) == 10


@pytest.mark.asyncio
class TestHybridSearch:
    """Keyword search finds what random (here: useless) vectors cannot."""

    @staticmethod
    async def _store_with_glossary(monkeypatch, session_id: str):
        import src.config as cfg_module

        # No vector hit passes this, so whatever comes back came from keywords.
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", 0.999)
        store, svc = make_vector_store()
        svc.uses_remote_embeddings = True
        chunks = make_chunks(40)
        chunks.append(
            TextChunk(
                text="Baseline: an agreed-to set of requirements that will have changes "
                "controlled through a formal approval process.",
                page_number=221,
                filename="handbook.pdf",
                chunk_index=40,
            )
        )
        await store.add_chunks(session_id, "doc-1", chunks)
        return store

    async def test_keyword_hit_reaches_the_results(self, monkeypatch):
        store = await self._store_with_glossary(monkeypatch, "hybrid-hit")
        results = await store.query("hybrid-hit", "How are changes to a baseline controlled?", 5)
        assert 221 in [r["metadata"]["page_number"] for r in results]
        assert -1.0 <= results[0]["score"] <= 1.0

    async def test_question_about_an_absent_word_is_not_a_keyword_hit(self, monkeypatch):
        store = await self._store_with_glossary(monkeypatch, "hybrid-miss")
        # Switch the fallback off to see what passes the gates on its own.
        monkeypatch.setattr(VectorStore, "_fallback_candidates", staticmethod(lambda c, n: []))
        # "baseline" alone is too little of this question to count as an answer.
        assert await store.query("hybrid-miss", "What is the baseline salary in Australia?", 5) == []
        assert await store.query("hybrid-miss", "How are baselines controlled?", 5)

    async def test_deleted_document_leaves_keyword_index(self, monkeypatch):
        store = await self._store_with_glossary(monkeypatch, "hybrid-delete")
        await store.query("hybrid-delete", "baseline changes controlled", 5)
        store.delete_document("hybrid-delete", "doc-1")
        assert store._collection_name("hybrid-delete") not in store._lexical_cache()
        assert await store.query("hybrid-delete", "baseline changes controlled", 5) == []

    @pytest.mark.parametrize("threshold", [-1.0, 0.3, 0.6, 0.999])
    async def test_never_worse_than_vector_only_search(self, monkeypatch, threshold):
        """The old vector-only answer comes back unchanged, in the same order.

        Keyword search may only add chunks after it, so a page the old search
        found can't move down or drop out.
        """
        import random

        import src.config as cfg_module

        store = await self._store_with_glossary(monkeypatch, f"hybrid-legacy-{threshold}")
        monkeypatch.setattr(cfg_module.settings, "MIN_RELEVANCE_SCORE", threshold)
        collection = store.client.get_collection(
            store._collection_name(f"hybrid-legacy-{threshold}")
        )
        words = ["baseline", "changes", "controlled", "requirements", "approval", "chunk"]
        for _ in range(40):
            question = " ".join(random.sample(words, 3)) + "?"
            embedding = [random.uniform(-1, 1) for _ in range(8)]
            store.embedding_service.embed_query = AsyncMock(return_value=embedding)
            old = _vector_only_query(store, collection, embedding, question, 5)
            new = [r["id"] for r in await store.query(f"hybrid-legacy-{threshold}", question, 5)]
            assert new[: len(old)] == old
            assert len(new) <= 5


def _vector_only_query(store, collection, embedding, question, n):
    """The search as it was before keyword search existed (commit 0090883)."""
    res = collection.query(
        query_embeddings=[embedding],
        n_results=n,
        include=["documents", "metadatas", "distances"],
    )
    candidates = [
        {
            "id": doc_id,
            "score": 1.0 - res["distances"][0][i],
            "keyword_score": VectorStore._legacy_keyword_score(question, res["documents"][0][i]),
        }
        for i, doc_id in enumerate(res["ids"][0])
    ]
    candidates.sort(key=lambda c: (c["keyword_score"], c["score"]), reverse=True)
    from src.config import settings

    chunks = [c for c in candidates if c["score"] >= settings.MIN_RELEVANCE_SCORE]
    if chunks:
        return [c["id"] for c in chunks]
    return [c["id"] for c in VectorStore._fallback_candidates(candidates, n)]
