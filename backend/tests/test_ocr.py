"""Text recognition for scanned PDF pages.

Most tests replace the OCR call so they run without Tesseract. The tests
marked `needs_tesseract` run the real engine and are skipped where it is absent.
"""

import io
import shutil
from pathlib import Path

import fitz
import pytest

from src.config import settings
from src.services import document_processor as dp
from src.services.document_processor import DocumentProcessor, OcrLimitError

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed"
)

SCAN_TEXT = "Invoice number 4471 is due on March 3"


def _scanned_page(doc: fitz.Document, text: str) -> None:
    """Add a page that holds only a picture of `text`, like a scanner makes."""
    src = fitz.open()
    page = src.new_page(width=595, height=842)
    page.insert_text((60, 120), text, fontsize=22)
    pix = page.get_pixmap(dpi=150)
    target = doc.new_page(width=595, height=842)
    target.insert_image(target.rect, pixmap=pix)
    src.close()


def _text_page(doc: fitz.Document, text: str) -> None:
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 120), text, fontsize=14)


def _write(tmp_path, name: str, build) -> str:
    doc = fitz.open()
    build(doc)
    path = tmp_path / name
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.fixture
def processor():
    return DocumentProcessor()


@pytest.fixture
def fake_ocr(monkeypatch):
    """Replace Tesseract: every recognized page reads 'scanned page N'."""
    calls: list[tuple[int, ...]] = []

    def recognize(_path, _mtime, _size, indexes, _language, _dpi):
        calls.append(indexes)
        return tuple(f"scanned page {i + 1}" for i in indexes)

    monkeypatch.setattr(dp, "_tessdata", lambda: "/fake/tessdata")
    monkeypatch.setattr(dp, "_recognize_pages", recognize)
    monkeypatch.setattr(settings, "OCR_ENABLED", True)
    return calls


class TestOcrRouting:
    def test_image_only_page_is_recognized_in_order(self, processor, tmp_path, fake_ocr):
        def build(d):
            _text_page(d, "Typed page one")
            _scanned_page(d, "x")
            _text_page(d, "Typed page three")

        path = _write(tmp_path, "mixed.pdf", build)
        pages = processor.parse(path, "mixed.pdf")

        assert [p.page_number for p in pages] == [1, 2, 3]
        assert pages[1].text == "scanned page 2"
        assert "Typed page one" in pages[0].text
        assert fake_ocr == [(1,)]

    def test_text_pdf_does_not_call_ocr(self, processor, tmp_path, fake_ocr):
        path = _write(tmp_path, "typed.pdf", lambda d: _text_page(d, "Only typed text"))
        processor.parse(path, "typed.pdf")
        assert fake_ocr == []

    def test_blank_page_without_image_is_skipped(self, processor, tmp_path, fake_ocr):
        path = _write(tmp_path, "blank.pdf", lambda d: d.new_page())
        assert processor.parse(path, "blank.pdf") == []
        assert fake_ocr == []

    def test_disabled_ocr_returns_no_text(self, processor, tmp_path, fake_ocr, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENABLED", False)
        path = _write(tmp_path, "scan.pdf", lambda d: _scanned_page(d, "x"))
        assert processor.parse(path, "scan.pdf") == []
        assert fake_ocr == []

    def test_missing_tesseract_returns_no_text(self, processor, tmp_path, monkeypatch):
        monkeypatch.setattr(dp, "_tessdata", lambda: None)
        path = _write(tmp_path, "scan.pdf", lambda d: _scanned_page(d, "x"))
        assert processor.parse(path, "scan.pdf") == []

    def test_ocr_crash_keeps_typed_pages(self, processor, tmp_path, monkeypatch):
        def boom(*_args):
            raise RuntimeError("tesseract died")

        monkeypatch.setattr(dp, "_tessdata", lambda: "/fake/tessdata")
        monkeypatch.setattr(dp, "_recognize_pages", boom)
        path = _write(
            tmp_path,
            "mixed.pdf",
            lambda d: (_text_page(d, "Typed page"), _scanned_page(d, "x")),
        )
        pages = processor.parse(path, "mixed.pdf")
        assert [p.page_number for p in pages] == [1]


class TestOcrLimit:
    def test_long_scan_is_rejected_with_a_clear_message(
        self, processor, tmp_path, fake_ocr, monkeypatch
    ):
        monkeypatch.setattr(settings, "OCR_MAX_PAGES", 2)
        path = _write(
            tmp_path, "long-scan.pdf", lambda d: [_scanned_page(d, "x") for _ in range(3)]
        )
        # Must reach the user as is, not be swallowed by the pypdf fallback.
        with pytest.raises(OcrLimitError, match="scan of 3 pages"):
            processor.parse(path, "long-scan.pdf")
        assert fake_ocr == []

    def test_text_pdf_with_many_pictures_reads_up_to_the_limit(
        self, processor, tmp_path, fake_ocr, monkeypatch
    ):
        monkeypatch.setattr(settings, "OCR_MAX_PAGES", 2)

        def build(d):
            _text_page(d, "Typed introduction")
            for _ in range(3):
                _scanned_page(d, "x")

        path = _write(tmp_path, "diagrams.pdf", build)
        pages = processor.parse(path, "diagrams.pdf")
        assert [p.page_number for p in pages] == [1, 2, 3]
        assert fake_ocr == [(1, 2)]


@needs_tesseract
class TestRealTesseract:
    def test_scanned_pdf_is_read(self, processor, tmp_path):
        dp._recognize_pages.cache_clear()
        path = _write(tmp_path, "scan.pdf", lambda d: _scanned_page(d, SCAN_TEXT))
        pages = processor.parse(path, "scan.pdf")

        assert len(pages) == 1
        text = pages[0].text
        assert "Invoice" in text and "4471" in text

    def test_preview_reuses_the_recognized_text(self, processor, tmp_path):
        dp._recognize_pages.cache_clear()
        path = _write(tmp_path, "scan.pdf", lambda d: _scanned_page(d, SCAN_TEXT))
        processor.parse(path, "scan.pdf")
        processor.build_preview(path, "scan.pdf")
        info = dp._recognize_pages.cache_info()
        assert info.misses == 1 and info.hits == 1


@needs_tesseract
@pytest.mark.asyncio
async def test_upload_of_a_scan_is_indexed(client, tmp_path):
    from tests.test_api_documents import HEADERS

    dp._recognize_pages.cache_clear()
    path = _write(tmp_path, "scan.pdf", lambda d: _scanned_page(d, SCAN_TEXT))
    body = Path(path).read_bytes()
    resp = await client.post(
        "/upload",
        files=[("files", ("scan.pdf", io.BytesIO(body), "application/pdf"))],
        headers=HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["chunk_count"] >= 1
