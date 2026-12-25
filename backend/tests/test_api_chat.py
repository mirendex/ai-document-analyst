import pytest

from src.services.chat_service import ChatService
from tests.conftest import TEST_MODEL

SESSION_ID = "test-session-001"
HEADERS = {"X-Session-ID": SESSION_ID}


@pytest.mark.asyncio
class TestChatValidation:
    async def test_chat_without_session_id_returns_400(self, client):
        resp = await client.post("/chat", json={"question": "hi", "model": TEST_MODEL})
        assert resp.status_code == 400

    async def test_chat_blank_question_returns_422(self, client):
        resp = await client.post(
            "/chat",
            json={"question": "   ", "model": TEST_MODEL},
            headers=HEADERS,
        )
        assert resp.status_code == 422

    async def test_chat_unsupported_model_returns_422(self, client):
        resp = await client.post(
            "/chat",
            json={"question": "hello", "model": "some/unlisted-model"},
            headers=HEADERS,
        )
        assert resp.status_code == 422

    async def test_chat_no_documents_streams_fallback_message(self, client):
        resp = await client.post(
            "/chat",
            json={"question": "hello", "model": TEST_MODEL},
            headers=HEADERS,
        )
        assert resp.status_code == 200
        body = resp.text
        assert "couldn't find this information" in body
        assert '"type": "done"' in body


@pytest.mark.asyncio
class TestChatErrors:
    async def test_retrieval_failure_streams_safe_error(self, client, vector_store, monkeypatch):
        async def boom(*_args, **_kwargs):
            raise RuntimeError("chroma at 10.0.0.5 refused, token=xyz")

        monkeypatch.setattr(vector_store, "query", boom)
        resp = await client.post(
            "/chat",
            json={"question": "hello", "model": TEST_MODEL},
            headers=HEADERS,
        )
        assert resp.status_code == 200
        assert '"type": "error"' in resp.text
        assert "xyz" not in resp.text and "10.0.0.5" not in resp.text
        assert '"type": "done"' in resp.text


def test_source_cards_carry_the_whole_chunk_and_its_document():
    text = "word " * 180
    chunks = [
        {"text": text, "metadata": {"doc_id": doc_id, "filename": "a.pdf", "page_number": 4}}
        for doc_id in ("first", "second")
    ]

    sources = ChatService._extract_sources(None, chunks)

    assert [s["doc_id"] for s in sources] == ["first", "second"]
    assert sources[0]["text"] == text
