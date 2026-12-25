import asyncio
import hashlib
import logging
import math
import re

from openai import (
    APIConnectionError,
    APIStatusError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)

from src.config import settings

logger = logging.getLogger(__name__)

_RETRYABLE = (APIConnectionError, InternalServerError, RateLimitError)
_MAX_RETRIES = 3
_RETRY_DELAY = 2.0
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


class EmbeddingUnavailableError(RuntimeError):
    """The remote embedding API is down or refused the request."""


class EmbeddingService:
    def __init__(self):
        self.client = None
        if settings.OPENROUTER_API_KEY:
            self.client = AsyncOpenAI(
                api_key=settings.OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1",
                timeout=60.0,
                default_headers={
                    "HTTP-Referer": "https://github.com/mirendex/ai-document-analyst",
                    "X-Title": "AI Document Analyst",
                },
            )
        self.model = settings.EMBEDDING_MODEL
        self.local_embedding_dim = settings.LOCAL_EMBEDDING_DIM

    @property
    def uses_remote_embeddings(self) -> bool:
        return self.client is not None

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        batch_size = 10
        all_embeddings: list[list[float]] = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            embeddings = await self._embed_batch_with_retry(batch)
            all_embeddings.extend(embeddings)

        return all_embeddings

    async def _embed_batch_with_retry(self, batch: list[str]) -> list[list[float]]:
        if self.client is None:
            logger.warning("OPENROUTER_API_KEY is not configured, using local fallback embeddings")
            return self._embed_batch_locally(batch)

        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = await self.client.embeddings.create(
                    model=self.model,
                    input=batch,
                )
                return [item.embedding for item in response.data]
            except _RETRYABLE as e:
                last_exc = e
                wait = _RETRY_DELAY * (2 ** attempt)
                if attempt < _MAX_RETRIES - 1:
                    logger.warning(
                        "Embedding attempt %d failed (%s), retrying in %.1fs",
                        attempt + 1,
                        e,
                        wait,
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.warning(
                        "Embedding attempt %d failed (%s)",
                        attempt + 1,
                        e,
                    )
            except APIStatusError as e:
                # A rejected key or an empty balance: retrying does not help.
                raise EmbeddingUnavailableError(
                    f"Embedding API error {e.status_code}: {e.message}"
                ) from e

        # Local hashing vectors live in a different space (and usually a different
        # dimension) than the remote model, so mixing them into a collection that
        # already holds remote vectors would break retrieval. Fail loudly instead.
        raise EmbeddingUnavailableError(
            f"Embedding API unavailable after {_MAX_RETRIES} attempts"
        ) from last_exc

    async def embed_query(self, text: str) -> list[float]:
        result = await self.embed_texts([text])
        return result[0]

    def _embed_batch_locally(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_text_locally(text) for text in texts]

    def _embed_text_locally(self, text: str) -> list[float]:
        vector = [0.0] * self.local_embedding_dim

        for token in _TOKEN_RE.findall(text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.local_embedding_dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            weight = 1.0 + min(len(token), 12) / 12
            vector[index] += sign * weight

        if not any(vector):
            vector[0] = 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector

        return [value / norm for value in vector]
