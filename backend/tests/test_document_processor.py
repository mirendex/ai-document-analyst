import io
import os
import tempfile

import pytest

from src.services.document_processor import DocumentProcessor, PageContent, TextChunk


@pytest.fixture
def processor():
    return DocumentProcessor()


class TestValidateFile:
    def test_valid_pdf(self, processor):
        assert processor.validate_file("report.pdf", 1024) is None

    def test_valid_txt(self, processor):
        assert processor.validate_file("notes.txt", 512) is None

    def test_valid_docx(self, processor):
        assert processor.validate_file("doc.docx", 2048) is None

    def test_unsupported_extension(self, processor):
        result = processor.validate_file("image.png", 100)
        assert result is not None
        assert ".png" in result

    def test_file_too_large(self, processor):
        size = 51 * 1024 * 1024
        result = processor.validate_file("big.pdf", size)
        assert result is not None
        assert "large" in result.lower()

    def test_exact_limit_is_valid(self, processor):
        size = 50 * 1024 * 1024
        assert processor.validate_file("ok.pdf", size) is None

    def test_case_insensitive_extension(self, processor):
        assert processor.validate_file("report.PDF", 100) is None
        assert processor.validate_file("report.TXT", 100) is None


class TestParseTxt:
    def test_parse_txt_returns_single_page(self, processor, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("Line one.\nLine two.\nLine three.", encoding="utf-8")
        pages = processor.parse(str(f), "test.txt")
        assert len(pages) == 1
        assert pages[0].page_number == 1
        assert pages[0].filename == "test.txt"
        assert "Line one" in pages[0].text

    def test_parse_empty_txt_returns_empty(self, processor, tmp_path):
        f = tmp_path / "empty.txt"
        f.write_text("   \n  ", encoding="utf-8")
        pages = processor.parse(str(f), "empty.txt")
        assert pages == []

    def test_parse_txt_handles_encoding(self, processor, tmp_path):
        f = tmp_path / "unicode.txt"
        f.write_text("Héllo wörld.", encoding="utf-8")
        pages = processor.parse(str(f), "unicode.txt")
        assert len(pages) == 1
        assert "wörld" in pages[0].text


class TestChunking:
    def test_chunk_single_page(self, processor):
        pages = [PageContent(text="A " * 600, page_number=1, filename="f.txt")]
        chunks = processor.chunk(pages)
        assert len(chunks) >= 1
        for i, chunk in enumerate(chunks):
            assert chunk.chunk_index == i
            assert chunk.page_number == 1
            assert chunk.filename == "f.txt"

    def test_chunk_preserves_page_numbers(self, processor):
        pages = [
            PageContent(text="Page one content. " * 50, page_number=1, filename="f.txt"),
            PageContent(text="Page two content. " * 50, page_number=2, filename="f.txt"),
        ]
        chunks = processor.chunk(pages)
        page_nums = {c.page_number for c in chunks}
        assert 1 in page_nums
        assert 2 in page_nums

    def test_chunk_indices_are_sequential(self, processor):
        pages = [PageContent(text="Word " * 500, page_number=1, filename="f.txt")]
        chunks = processor.chunk(pages)
        assert [c.chunk_index for c in chunks] == list(range(len(chunks)))

    def test_chunk_empty_pages_returns_empty(self, processor):
        assert processor.chunk([]) == []

    def test_chunk_respects_chunk_size(self, processor):
        pages = [PageContent(text="A " * 1000, page_number=1, filename="f.txt")]
        chunks = processor.chunk(pages)
        for chunk in chunks:
            assert len(chunk.text) <= 1200

    def test_chunk_multi_page_indices_are_global(self, processor):
        pages = [
            PageContent(text="X " * 600, page_number=p, filename="f.txt")
            for p in range(1, 4)
        ]
        chunks = processor.chunk(pages)
        indices = [c.chunk_index for c in chunks]
        assert indices == sorted(indices)
        assert len(set(indices)) == len(indices)


class _FakePdfPage:
    def __init__(self, responses):
        self._responses = responses

    def extract_text(self, extraction_mode=None):
        key = extraction_mode or "default"
        result = self._responses[key]
        if isinstance(result, Exception):
            raise result
        return result


class _FakePdfReader:
    def __init__(self, _file, pages):
        self.pages = pages


class _FakeFitzPage:
    def __init__(self, text):
        self._text = text

    def get_text(self, _mode):
        return self._text


class _FakeFitzDocument:
    def __init__(self, pages):
        self._pages = pages
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def load_page(self, index):
        return _FakeFitzPage(self._pages[index])

    def __iter__(self):
        for text in self._pages:
            yield _FakeFitzPage(text)

    def __len__(self):
        return len(self._pages)

    def close(self):
        self.closed = True


class TestParsePdf:
    def test_parse_pdf_uses_pymupdf_primary(self, processor, tmp_path, monkeypatch):
        pdf_path = tmp_path / "primary.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n")

        monkeypatch.setattr(
            "src.services.document_processor.fitz.open",
            lambda _path: _FakeFitzDocument(["Page 1", "", "Page 3"]),
        )

        parsed = processor.parse(str(pdf_path), "primary.pdf")

        assert len(parsed) == 2
        assert parsed[0].text == "Page 1"
        assert parsed[1].page_number == 3

    def test_parse_pdf_falls_back_to_pypdf(self, processor, tmp_path, monkeypatch):
        pdf_path = tmp_path / "broken.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n")

        pages = [
            _FakePdfPage(
                {
                    "default": RuntimeError("bad page"),
                    "layout": RuntimeError("still bad"),
                }
            ),
            _FakePdfPage({"default": "Working page", "layout": "Working page"}),
        ]

        monkeypatch.setattr(
            "src.services.document_processor.fitz.open",
            lambda _path: (_ for _ in ()).throw(RuntimeError("fitz failed")),
        )
        monkeypatch.setattr(
            "src.services.document_processor.pypdf.PdfReader",
            lambda file_obj: _FakePdfReader(file_obj, pages),
        )

        parsed = processor.parse(str(pdf_path), "broken.pdf")

        assert len(parsed) == 1
        assert parsed[0].page_number == 2
        assert parsed[0].text == "Working page"

    def test_count_pages_uses_real_pdf_page_count(self, processor, tmp_path, monkeypatch):
        pdf_path = tmp_path / "count.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n")

        monkeypatch.setattr(
            "src.services.document_processor.fitz.open",
            lambda _path: _FakeFitzDocument(["Page 1", "", "Page 3", ""]),
        )

        assert processor.count_pages(str(pdf_path), "count.pdf") == 4


class TestParseUnsupportedFormat:
    def test_unsupported_raises(self, processor, tmp_path):
        f = tmp_path / "file.csv"
        f.write_text("a,b,c")
        with pytest.raises(ValueError, match="Unsupported"):
            processor.parse(str(f), "file.csv")
