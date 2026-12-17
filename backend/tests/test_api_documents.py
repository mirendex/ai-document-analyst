import io

import pytest

SESSION_ID = "test-session-001"
HEADERS = {"X-Session-ID": SESSION_ID}


@pytest.mark.asyncio
class TestHealth:
    async def test_health_returns_ok(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
class TestUpload:
    async def test_upload_txt_file(self, client):
        content = ("This is a test document. " * 40).encode()
        resp = await client.post(
            "/upload",
            files=[("files", ("test.txt", io.BytesIO(content), "text/plain"))],
            headers=HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["filename"] == "test.txt"
        assert data[0]["chunk_count"] >= 1
        assert data[0]["page_count"] == 1

    async def test_upload_without_session_id_returns_400(self, client):
        content = b"hello"
        resp = await client.post(
            "/upload",
            files=[("files", ("test.txt", io.BytesIO(content), "text/plain"))],
        )
        assert resp.status_code == 400

    async def test_upload_unsupported_format_returns_400(self, client):
        resp = await client.post(
            "/upload",
            files=[("files", ("image.png", io.BytesIO(b"fake png"), "image/png"))],
            headers=HEADERS,
        )
        assert resp.status_code == 400

    async def test_upload_invalid_session_id_returns_400(self, client):
        content = b"hello"
        resp = await client.post(
            "/upload",
            files=[("files", ("test.txt", io.BytesIO(content), "text/plain"))],
            headers={"X-Session-ID": "../../etc/passwd"},
        )
        assert resp.status_code == 400

    async def test_upload_sanitizes_path_traversal_filename(self, client):
        content = ("Traversal test content. " * 20).encode()
        resp = await client.post(
            "/upload",
            files=[("files", ("../../evil.txt", io.BytesIO(content), "text/plain"))],
            headers=HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data[0]["filename"] == "evil.txt"

    async def test_upload_multiple_files(self, client):
        content = ("Content for document. " * 30).encode()
        resp = await client.post(
            "/upload",
            files=[
                ("files", ("a.txt", io.BytesIO(content), "text/plain")),
                ("files", ("b.txt", io.BytesIO(content), "text/plain")),
            ],
            headers=HEADERS,
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    async def test_upload_zero_bytes_returns_400(self, client):
        resp = await client.post(
            "/upload",
            files=[("files", ("empty.pdf", io.BytesIO(b""), "application/pdf"))],
            headers=HEADERS,
        )
        assert resp.status_code == 400
        assert "empty" in resp.json()["detail"]

    async def test_upload_without_text_returns_422_and_no_record(self, client):
        resp = await client.post(
            "/upload",
            files=[("files", ("blank.txt", io.BytesIO(b"   "), "text/plain"))],
            headers=HEADERS,
        )
        assert resp.status_code == 422
        assert "no text found" in resp.json()["detail"]
        listed = await client.get("/documents", headers=HEADERS)
        assert listed.json() == []

    async def test_upload_exceeds_session_limit(self, client, monkeypatch):
        from src.config import settings
        monkeypatch.setattr(settings, "MAX_FILES_PER_SESSION", 2)
        content = ("Some content. " * 20).encode()
        files = [
            ("files", (f"f{i}.txt", io.BytesIO(content), "text/plain"))
            for i in range(3)
        ]
        resp = await client.post("/upload", files=files, headers=HEADERS)
        assert resp.status_code == 400

    async def test_uploaded_doc_has_id_and_timestamps(self, client):
        content = ("Some content here. " * 20).encode()
        resp = await client.post(
            "/upload",
            files=[("files", ("doc.txt", io.BytesIO(content), "text/plain"))],
            headers=HEADERS,
        )
        data = resp.json()[0]
        assert "id" in data
        assert "created_at" in data
        assert len(data["id"]) > 0


@pytest.mark.asyncio
class TestListDocuments:
    async def test_list_returns_empty_for_new_session(self, client):
        resp = await client.get("/documents", headers={"X-Session-ID": "brand-new"})
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_returns_uploaded_docs(self, client):
        content = ("Test content. " * 30).encode()
        await client.post(
            "/upload",
            files=[("files", ("doc.txt", io.BytesIO(content), "text/plain"))],
            headers=HEADERS,
        )
        resp = await client.get("/documents", headers=HEADERS)
        assert resp.status_code == 200
        docs = resp.json()
        assert len(docs) == 1
        assert docs[0]["filename"] == "doc.txt"

    async def test_list_isolates_sessions(self, client):
        content = ("Isolated content. " * 20).encode()
        await client.post(
            "/upload",
            files=[("files", ("private.txt", io.BytesIO(content), "text/plain"))],
            headers={"X-Session-ID": "session-A"},
        )
        resp = await client.get("/documents", headers={"X-Session-ID": "session-B"})
        assert resp.json() == []

    async def test_list_without_session_returns_400(self, client):
        resp = await client.get("/documents")
        assert resp.status_code == 400


@pytest.mark.asyncio
class TestDeleteDocument:
    async def test_delete_existing_document(self, client):
        content = ("Delete me content. " * 30).encode()
        upload_resp = await client.post(
            "/upload",
            files=[("files", ("del.txt", io.BytesIO(content), "text/plain"))],
            headers=HEADERS,
        )
        doc_id = upload_resp.json()[0]["id"]

        del_resp = await client.delete(f"/documents/{doc_id}", headers=HEADERS)
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "deleted"

        list_resp = await client.get("/documents", headers=HEADERS)
        assert list_resp.json() == []

    async def test_delete_nonexistent_returns_404(self, client):
        resp = await client.delete("/documents/ghost-id", headers=HEADERS)
        assert resp.status_code == 404

    async def test_delete_without_session_returns_400(self, client):
        resp = await client.delete("/documents/any-id")
        assert resp.status_code == 400

    async def test_delete_other_sessions_document_returns_404(self, client):
        content = ("Protected content. " * 30).encode()
        upload_resp = await client.post(
            "/upload",
            files=[("files", ("private.txt", io.BytesIO(content), "text/plain"))],
            headers={"X-Session-ID": "owner-session"},
        )
        doc_id = upload_resp.json()[0]["id"]

        resp = await client.delete(
            f"/documents/{doc_id}", headers={"X-Session-ID": "other-session"}
        )
        assert resp.status_code == 404


@pytest.mark.asyncio
class TestClearSession:
    async def test_clear_session_removes_all_docs(self, client):
        content = ("Clear session content. " * 30).encode()
        for name in ("x.txt", "y.txt"):
            await client.post(
                "/upload",
                files=[("files", (name, io.BytesIO(content), "text/plain"))],
                headers={"X-Session-ID": "clear-sess"},
            )

        resp = await client.delete("/session", headers={"X-Session-ID": "clear-sess"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "cleared"
        assert data["deleted_count"] == 2

        list_resp = await client.get("/documents", headers={"X-Session-ID": "clear-sess"})
        assert list_resp.json() == []

    async def test_clear_without_session_returns_400(self, client):
        resp = await client.delete("/session")
        assert resp.status_code == 400

    async def test_clear_empty_session_returns_zero(self, client):
        resp = await client.delete("/session", headers={"X-Session-ID": "empty-clear"})
        assert resp.status_code == 200
        assert resp.json()["deleted_count"] == 0


@pytest.mark.asyncio
class TestUploadErrors:
    async def _upload(self, client):
        return await client.post(
            "/upload",
            files=[("files", ("notes.txt", io.BytesIO(b"Quarterly revenue grew. " * 20), "text/plain"))],
            headers=HEADERS,
        )

    async def test_internal_error_text_is_not_returned(self, client, vector_store, monkeypatch):
        async def boom(*_args, **_kwargs):
            raise RuntimeError("secret internal path /var/lib/app/key=abc123")

        monkeypatch.setattr(vector_store, "add_chunks", boom)
        resp = await self._upload(client)
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert "notes.txt" in detail
        assert "abc123" not in detail and "/var/lib" not in detail

    async def test_embedding_outage_returns_503(self, client, vector_store, monkeypatch):
        from src.services.embedding_service import EmbeddingUnavailableError

        async def down(*_args, **_kwargs):
            raise EmbeddingUnavailableError("provider timeout, request id 42")

        monkeypatch.setattr(vector_store, "add_chunks", down)
        resp = await self._upload(client)
        assert resp.status_code == 503
        assert "request id" not in resp.json()["detail"]

    async def test_dimension_mismatch_returns_409(self, client, vector_store, monkeypatch):
        from src.services.vector_store import EmbeddingDimensionMismatchError

        async def mismatch(*_args, **_kwargs):
            raise EmbeddingDimensionMismatchError("dims")

        monkeypatch.setattr(vector_store, "add_chunks", mismatch)
        resp = await self._upload(client)
        assert resp.status_code == 409

    async def test_failed_upload_leaves_no_record(self, client, vector_store, monkeypatch):
        async def boom(*_args, **_kwargs):
            raise RuntimeError("x")

        monkeypatch.setattr(vector_store, "add_chunks", boom)
        await self._upload(client)
        resp = await client.get("/documents", headers=HEADERS)
        assert resp.json() == []
