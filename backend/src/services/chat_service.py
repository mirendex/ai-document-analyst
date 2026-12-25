import json
import logging
from collections.abc import AsyncGenerator

from openai import AsyncOpenAI

from src.config import settings
from src.services import daily_budget
from src.services.vector_store import VectorStore

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a precise document analyst. Answer questions ONLY based on the provided document excerpts below.

Rules:
- If the answer is not in the documents, say exactly: "I couldn't find this information in the provided documents."
- Always respond in the same language the user asked in.
- After each factual claim, add a reference: [File: {filename}, Page: {page}]
- Be concise. Prefer bullet points for lists of facts.
- Never make up information or use outside knowledge."""

RETRIEVAL_ERROR_MESSAGE = "Could not search the documents right now. Please try again in a moment."
DAILY_LIMIT_MESSAGE = "The daily question limit of this demo is reached. Please come back tomorrow."
MODEL_ERROR_MESSAGE = "The model did not answer. Please try again or pick another model."


class ChatService:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store
        self.client = None
        if settings.OPENROUTER_API_KEY:
            self.client = AsyncOpenAI(
                api_key=settings.OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1",
                default_headers={
                    "HTTP-Referer": "https://github.com/mirendex/ai-document-analyst",
                    "X-Title": "AI Document Analyst",
                },
            )

    async def stream_answer(
        self,
        session_id: str,
        question: str,
        model: str,
    ) -> AsyncGenerator[str, None]:
        try:
            chunks = await self.vector_store.query(
                session_id,
                question,
                n_results=settings.MAX_CHUNKS_FOR_CONTEXT,
            )
        except Exception:
            logger.exception("Retrieval failed for session %s", session_id)
            yield self._event("error", {"message": RETRIEVAL_ERROR_MESSAGE})
            yield self._event("done", {})
            return

        if not chunks:
            yield self._event("token", {"content": "I couldn't find this information in the provided documents."})
            yield self._event("sources", {"sources": []})
            yield self._event("done", {})
            return

        context = self._build_context(chunks)
        sources = self._extract_sources(chunks)

        if self.client is None:
            yield self._event("error", {"message": "OPENROUTER_API_KEY is not configured."})
            yield self._event("done", {})
            return

        try:
            daily_budget.questions.spend(1, settings.DAILY_QUESTION_LIMIT)
        except daily_budget.DailyLimitError:
            logger.warning("Daily question limit reached")
            yield self._event("error", {"message": DAILY_LIMIT_MESSAGE})
            yield self._event("done", {})
            return

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Document excerpts:\n\n{context}\n\nQuestion: {question}",
            },
        ]

        try:
            stream = await self.client.chat.completions.create(
                model=model,
                messages=messages,
                stream=True,
                temperature=0.1,
                max_tokens=2048,
            )

            async for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta and delta.content:
                    yield self._event("token", {"content": delta.content})

        except Exception:
            # Provider errors can carry request ids, account details or raw payloads.
            # Log them in full, show the user a short message.
            logger.exception("Streaming error")
            yield self._event("error", {"message": MODEL_ERROR_MESSAGE})
            yield self._event("done", {})
            return

        yield self._event("sources", {"sources": sources})
        yield self._event("done", {})

    def _build_context(self, chunks: list[dict]) -> str:
        parts = []
        for i, c in enumerate(chunks, 1):
            meta = c["metadata"]
            parts.append(
                f"[Excerpt {i} | File: {meta['filename']}, Page: {meta['page_number']}]\n{c['text']}"
            )
        return "\n\n---\n\n".join(parts)

    def _extract_sources(self, chunks: list[dict]) -> list[dict]:
        seen: set[str] = set()
        sources = []
        for c in chunks:
            meta = c["metadata"]
            key = f"{meta.get('doc_id')}:{meta['page_number']}:{c['text'][:50]}"
            if key not in seen:
                seen.add(key)
                sources.append(
                    {
                        "doc_id": meta.get("doc_id"),
                        "file": meta["filename"],
                        "page": meta["page_number"],
                        # The whole chunk: the preview highlights exactly this text.
                        "text": c["text"],
                    }
                )
        return sources

    @staticmethod
    def _event(event_type: str, data: dict) -> str:
        return f"data: {json.dumps({'type': event_type, **data})}\n\n"
