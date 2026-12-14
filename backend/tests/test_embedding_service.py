from unittest.mock import AsyncMock, MagicMock

import pytest
from openai import APIConnectionError

from src.services.embedding_service import EmbeddingService, EmbeddingUnavailableError


@pytest.mark.asyncio
async def test_embed_texts_uses_local_fallback_without_api_key(monkeypatch):
    monkeypatch.setattr("src.services.embedding_service.settings.OPENROUTER_API_KEY", "")
    monkeypatch.setattr("src.services.embedding_service.settings.LOCAL_EMBEDDING_DIM", 32)

    service = EmbeddingService()

    embeddings = await service.embed_texts(["Revenue grew in Q3", "Revenue grew in Q3"])

    assert len(embeddings) == 2
    assert len(embeddings[0]) == 32
    assert embeddings[0] == embeddings[1]


@pytest.mark.asyncio
async def test_embed_texts_raises_after_connection_errors(monkeypatch):
    """A remote failure must not switch to local vectors from another space."""
    monkeypatch.setattr("src.services.embedding_service.settings.OPENROUTER_API_KEY", "test-key")

    service = EmbeddingService()
    service.client = MagicMock()
    service.client.embeddings.create = AsyncMock(
        side_effect=APIConnectionError(request=MagicMock())
    )

    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.services.embedding_service.asyncio.sleep", sleep_mock)

    with pytest.raises(EmbeddingUnavailableError):
        await service.embed_texts(["Fallback text"])

    assert service.client.embeddings.create.await_count == 3
    assert sleep_mock.await_count == 2
