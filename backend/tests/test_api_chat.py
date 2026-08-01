import pytest

SESSION_ID = "test-session-001"
HEADERS = {"X-Session-ID": SESSION_ID}


@pytest.mark.asyncio
class TestChatValidation:
    async def test_chat_without_session_id_returns_400(self, client):
        resp = await client.post("/chat", json={"question": "hi", "model": "google/gemini-3-flash-preview"})
        assert resp.status_code == 400

    async def test_chat_blank_question_returns_422(self, client):
        resp = await client.post(
            "/chat",
            json={"question": "   ", "model": "google/gemini-3-flash-preview"},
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
            json={"question": "hello", "model": "google/gemini-3-flash-preview"},
            headers=HEADERS,
        )
        assert resp.status_code == 200
        body = resp.text
        assert "couldn't find this information" in body
        assert '"type": "done"' in body
