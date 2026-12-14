"""The retrieval eval runs offline: local hash embeddings and an in-memory Chroma."""

import chromadb
import pytest

from evals.retrieval_eval import (
    CaseResult,
    mean_reciprocal_rank,
    recall_at_k,
    run_eval,
)
from src.services.document_processor import TextChunk
from src.services.embedding_service import EmbeddingService
from src.services.vector_store import VectorStore


def test_metrics():
    results = [
        CaseResult("a", [3], [3, 1, 2]),
        CaseResult("b", [7], [1, 7, 2]),
        CaseResult("c", [9], [1, 2, 4]),
    ]
    assert recall_at_k(results, 1) == pytest.approx(1 / 3)
    assert recall_at_k(results, 2) == pytest.approx(2 / 3)
    assert mean_reciprocal_rank(results) == pytest.approx((1 + 0.5 + 0) / 3)
    assert recall_at_k([], 5) == 0.0


@pytest.mark.asyncio
async def test_pipeline_finds_the_right_page(monkeypatch):
    monkeypatch.setattr("src.services.embedding_service.settings.OPENROUTER_API_KEY", "")
    store = VectorStore(EmbeddingService(), client=chromadb.EphemeralClient())

    pages = {
        1: "The quarterly revenue grew by twelve percent thanks to new enterprise contracts.",
        2: "Employees may take up to twenty days of paid vacation per calendar year.",
        3: "The data retention policy keeps server logs for ninety days before deletion.",
        4: "Office plants are watered every Monday by the facilities team.",
    }
    chunks = [
        TextChunk(text=text, page_number=page, filename="handbook.pdf", chunk_index=page)
        for page, text in pages.items()
    ]
    await store.add_chunks("eval-test", "doc", chunks)

    cases = [
        {"question": "How many vacation days do employees get?", "pages": [2]},
        {"question": "How long are server logs kept?", "pages": [3]},
        {"question": "How much did revenue grow?", "pages": [1]},
    ]
    results = await run_eval(store, "eval-test", cases, k=2)
    assert recall_at_k(results, 1) == 1.0
