import io
import os
import time
import zipfile
from datetime import UTC, datetime, timedelta

import fitz
import pytest
from docx import Document as DocxDocument

from src.config import settings
from src.models.db_models import Document
from src.services import daily_budget
from src.services.chat_service import ChatService
from src.services.document_processor import DocumentProcessor, _page_dpi
from src.services.isolated_parser import IsolatedParser
from src.services.session_cleanup import delete_expired_sessions

HEADERS = {"X-Session-ID": "hardening-session"}


@pytest.fixture(autouse=True)
def fresh_budgets(monkeypatch):
    monkeypatch.setattr(daily_budget, "questions", daily_budget.DailyBudget())
    monkeypatch.setattr(daily_budget, "chunks", daily_budget.DailyBudget())


def _huge_page_pdf(path, side: int) -> str:
    """One page of side x side points with a tiny image and no text: goes to OCR."""
    with fitz.open() as doc:
        page = doc.new_page(width=side, height=side)
        pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20))
        pixmap.clear_with(200)
        page.insert_image(page.rect, pixmap=pixmap)
        doc.save(str(path), deflate=True)
    return str(path)


def _docx_with_paragraphs(path, megabytes: int) -> str:
    source = io.BytesIO()
    DocxDocument().save(source)
    paragraph = b"<w:p><w:r><w:t>a</w:t></w:r></w:p>"
    filler = paragraph * (megabytes * 1024 * 1024 // len(paragraph))
    with (
        zipfile.ZipFile(source) as original,
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for name in original.namelist():
            data = original.read(name)
            if name == "word/document.xml":
                data = data.replace(b"<w:sectPr", filler + b"<w:sectPr", 1)
            target.writestr(name, data)
    return str(path)


class TestCraftedFiles:
    def test_oversized_page_is_recognized_at_a_lower_resolution(self, tmp_path):
        with fitz.open(_huge_page_pdf(tmp_path / "huge.pdf", 14400)) as doc:
            page = doc[0]
            dpi = _page_dpi(page, 200)
            pixels = page.rect.width * page.rect.height * (dpi / 72) ** 2
        assert 1 <= dpi < 200
        assert pixels <= settings.OCR_MAX_PIXELS

    def test_normal_page_keeps_its_resolution(self):
        with fitz.open() as doc:
            assert _page_dpi(doc.new_page(), 200) == 200

    def test_docx_that_unpacks_to_too_much_is_refused(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.services.document_processor.MAX_DOCX_UNPACKED_MB", 1)
        path = _docx_with_paragraphs(tmp_path / "bomb.docx", 2)
        assert os.path.getsize(path) < 100_000
        with pytest.raises(ValueError, match="unpacks to more than"):
            DocumentProcessor().parse(path, "bomb.docx")

    @pytest.mark.asyncio
    async def test_slow_file_is_stopped_by_the_timeout(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "PARSE_TIMEOUT_SECONDS", 3)
        path = _docx_with_paragraphs(tmp_path / "slow.docx", 30)
        started = time.monotonic()
        with pytest.raises(ValueError, match="too long"):
            await IsolatedParser().extract(path, "slow.docx")
        assert time.monotonic() - started < 10

    @pytest.mark.asyncio
    async def test_parser_does_not_exceed_its_memory_limit(self, tmp_path, monkeypatch):
        # The default resolution cap is lifted, so only the process limit is left.
        monkeypatch.setenv("OCR_MAX_PIXELS", str(10**12))
        path = _huge_page_pdf(tmp_path / "huge.pdf", 14400)
        try:
            page_count, chunks = await IsolatedParser().extract(path, "huge.pdf")
        except RuntimeError:
            return  # the child died, the API did not
        assert (page_count, chunks) == (1, [])

    @pytest.mark.asyncio
    async def test_too_much_text_is_refused(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MAX_CHUNKS_PER_FILE", "3")
        path = tmp_path / "long.txt"
        path.write_text("word " * 5000)
        with pytest.raises(ValueError, match="too much text"):
            await IsolatedParser().extract(str(path), "long.txt")

    @pytest.mark.asyncio
    async def test_parser_process_does_not_get_the_api_key(self, tmp_path, monkeypatch):
        seen = {}

        async def fake_run(_command, *, cwd, env, check):
            seen.update(env)
            raise TimeoutError

        monkeypatch.setenv("OPENROUTER_API_KEY", "secret")
        monkeypatch.setattr("src.services.isolated_parser.anyio.run_process", fake_run)
        with pytest.raises(ValueError):
            await IsolatedParser().extract("x.txt", "x.txt")
        assert seen and "OPENROUTER_API_KEY" not in seen


def test_budget_blocks_over_the_limit_and_renews_the_next_day():
    budget = daily_budget.DailyBudget()
    budget.spend(8, 10)
    with pytest.raises(daily_budget.DailyLimitError):
        budget.spend(3, 10)
    budget.spend(2, 10)
    budget._day -= timedelta(days=1)
    budget.spend(10, 10)
    budget.spend(10**6, 0)


@pytest.mark.asyncio
class TestDeploymentLimits:
    async def test_question_over_the_daily_limit_never_reaches_the_model(self, monkeypatch):
        monkeypatch.setattr(settings, "DAILY_QUESTION_LIMIT", 1)
        monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "test-key")
        calls = []

        class Store:
            async def query(self, *_args, **_kwargs):
                return [{"text": "t", "metadata": {"filename": "a.txt", "page_number": 1}}]

        async def create(**kwargs):
            calls.append(kwargs)
            raise RuntimeError("offline")

        service = ChatService(Store())
        monkeypatch.setattr(service.client.chat.completions, "create", create)
        for _ in range(3):
            answer = "".join([part async for part in service.stream_answer("s", "q", "m")])
        assert len(calls) == 1
        assert "daily question limit" in answer

    async def test_upload_over_the_daily_limit_returns_429(self, client, monkeypatch):
        monkeypatch.setattr(settings, "DAILY_CHUNK_LIMIT", 2)
        files = [("files", ("long.txt", b"word " * 2000, "text/plain"))]
        resp = await client.post("/upload", files=files, headers=HEADERS)
        assert resp.status_code == 429
        assert (await client.get("/documents", headers=HEADERS)).json() == []

    async def test_upload_to_full_storage_returns_503(self, client, monkeypatch):
        monkeypatch.setattr(settings, "MAX_STORAGE_MB", 1)
        big = b"word " * 200_000
        first = [("files", ("a.txt", big, "text/plain"))]
        assert (await client.post("/upload", files=first, headers=HEADERS)).status_code == 200
        other = {"X-Session-ID": "another-session"}
        resp = await client.post("/upload", files=first, headers=other)
        assert resp.status_code == 503

    async def test_only_expired_sessions_are_deleted(self, repo, vector_store, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
        monkeypatch.setattr(settings, "SESSION_TTL_HOURS", 24)
        paths = {}
        for session, hours in (("old", 30), ("fresh", 1), ("reused", 30), ("reused", 1)):
            (tmp_path / session).mkdir(exist_ok=True)
            path = tmp_path / session / f"{hours}.txt"
            path.write_text("x")
            paths[(session, hours)] = path
            await repo.create(
                Document(
                    session_id=session,
                    filename=path.name,
                    file_size=1,
                    file_path=str(path),
                    created_at=datetime.now(UTC) - timedelta(hours=hours),
                )
            )
        assert await delete_expired_sessions(repo, vector_store) == 1
        assert not (tmp_path / "old").exists()
        assert await repo.get_by_session("old") == []
        assert len(await repo.get_by_session("reused")) == 2
        assert paths[("fresh", 1)].exists() and paths[("reused", 30)].exists()
