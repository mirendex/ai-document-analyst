from datetime import datetime, timezone

import pytest
import pytest_asyncio

from src.models.db_models import Document


def make_doc(**kwargs) -> Document:
    defaults = dict(
        id="doc-1",
        session_id="session-abc",
        filename="report.pdf",
        file_size=1024,
        page_count=5,
        chunk_count=10,
        file_path="/tmp/report.pdf",
        created_at=datetime.now(timezone.utc),
    )
    defaults.update(kwargs)
    return Document(**defaults)


@pytest.mark.asyncio
class TestDocumentRepository:
    async def test_create_and_get_by_id(self, repo):
        doc = make_doc()
        created = await repo.create(doc)
        fetched = await repo.get_by_id(created.id)
        assert fetched is not None
        assert fetched.id == "doc-1"
        assert fetched.filename == "report.pdf"

    async def test_get_by_id_missing_returns_none(self, repo):
        result = await repo.get_by_id("nonexistent")
        assert result is None

    async def test_get_by_session_returns_all_session_docs(self, repo):
        await repo.create(make_doc(id="d1", session_id="s1"))
        await repo.create(make_doc(id="d2", session_id="s1"))
        await repo.create(make_doc(id="d3", session_id="s2"))

        docs = await repo.get_by_session("s1")
        assert len(docs) == 2
        ids = {d.id for d in docs}
        assert ids == {"d1", "d2"}

    async def test_get_by_session_empty(self, repo):
        docs = await repo.get_by_session("no-such-session")
        assert docs == []

    async def test_delete_by_id_removes_doc(self, repo):
        await repo.create(make_doc(id="d-del"))
        deleted = await repo.delete_by_id("d-del")
        assert deleted is True
        assert await repo.get_by_id("d-del") is None

    async def test_delete_by_id_nonexistent_returns_false(self, repo):
        result = await repo.delete_by_id("ghost-id")
        assert result is False

    async def test_delete_by_session_removes_all(self, repo):
        await repo.create(make_doc(id="a1", session_id="sess-x"))
        await repo.create(make_doc(id="a2", session_id="sess-x"))
        await repo.create(make_doc(id="a3", session_id="sess-y"))

        count = await repo.delete_by_session("sess-x")
        assert count == 2
        assert await repo.get_by_session("sess-x") == []
        assert len(await repo.get_by_session("sess-y")) == 1

    async def test_delete_by_session_returns_zero_if_none(self, repo):
        count = await repo.delete_by_session("empty-session")
        assert count == 0

    async def test_get_by_session_ordered_by_created_at(self, repo):
        t1 = datetime(2025, 1, 1, tzinfo=timezone.utc)
        t2 = datetime(2025, 1, 2, tzinfo=timezone.utc)
        t3 = datetime(2025, 1, 3, tzinfo=timezone.utc)
        await repo.create(make_doc(id="c3", session_id="ord", created_at=t3))
        await repo.create(make_doc(id="c1", session_id="ord", created_at=t1))
        await repo.create(make_doc(id="c2", session_id="ord", created_at=t2))

        docs = await repo.get_by_session("ord")
        assert [d.id for d in docs] == ["c1", "c2", "c3"]
