import functools
import logging
import math
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import fitz
import pypdf
from docx import Document as DocxDocument
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import settings

logger = logging.getLogger(__name__)

MAX_DOCX_UNPACKED_MB = 200


class OcrLimitError(ValueError):
    """A scanned PDF has more pages without text than OCR is allowed to read."""


@functools.cache
def _tessdata() -> str | None:
    """Tesseract's language data folder, or None when Tesseract is not installed."""
    try:
        return fitz.get_tessdata()
    except Exception:
        logger.warning("Tesseract not found, scanned PDF pages will not be recognized")
        return None


@functools.lru_cache(maxsize=8)
def _recognize_pages(
    file_path: str,
    _mtime_ns: int,
    _size: int,
    indexes: tuple[int, ...],
    language: str,
    dpi: int,
) -> tuple[str, ...]:
    """Run OCR on the given 0-based pages.

    Upload and preview both parse the same file, so the result is cached by path,
    modification time and size: the preview does not recognize the scan again.
    """
    tessdata = _tessdata()
    texts: list[str] = []
    with fitz.open(file_path) as doc:
        for index in indexes:
            page = doc.load_page(index)
            try:
                textpage = page.get_textpage_ocr(
                    language=language, dpi=_page_dpi(page, dpi), full=True, tessdata=tessdata
                )
                texts.append(page.get_text("text", textpage=textpage) or "")
            except Exception:
                logger.warning(
                    "OCR failed on a page",
                    extra={"pdf_page_number": index + 1},
                    exc_info=True,
                )
                texts.append("")
    return tuple(texts)


def _page_dpi(page, dpi: int) -> int:
    """Lower the resolution of an oversized page to fit OCR_MAX_PIXELS."""
    pixels = page.rect.width * page.rect.height * (dpi / 72) ** 2
    if pixels <= settings.OCR_MAX_PIXELS:
        return dpi
    return max(1, int(dpi * math.sqrt(settings.OCR_MAX_PIXELS / pixels)))


def _open_docx(file_path: str):
    """Open a DOCX, refusing one that unpacks to far more than it weighs."""
    with zipfile.ZipFile(file_path) as archive:
        unpacked = sum(item.file_size for item in archive.infolist())
    if unpacked > MAX_DOCX_UNPACKED_MB * 1024 * 1024:
        raise ValueError(f"it unpacks to more than {MAX_DOCX_UNPACKED_MB} MB")
    return DocxDocument(file_path)


def _has_images(page) -> bool:
    try:
        return bool(page.get_image_info())
    except Exception:
        return False


@dataclass
class PageContent:
    text: str
    page_number: int
    filename: str


@dataclass
class TextChunk:
    text: str
    page_number: int
    filename: str
    chunk_index: int


@dataclass
class PreviewBlock:
    kind: str
    text: str
    level: int | None = None


@dataclass
class PreviewPage:
    text: str
    page_number: int
    filename: str
    blocks: list[PreviewBlock]


class DocumentProcessor:
    SUPPORTED_EXTENSIONS = frozenset({".pdf", ".txt", ".docx"})

    def __init__(self):
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", " "],
        )

    def validate_file(self, filename: str, file_size: int) -> str | None:
        ext = Path(filename).suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            return f"Unsupported format: {ext}. Supported: {', '.join(self.SUPPORTED_EXTENSIONS)}"
        if file_size > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            return f"File too large. Maximum: {settings.MAX_FILE_SIZE_MB}MB"
        return None

    def parse(self, file_path: str, filename: str) -> list[PageContent]:
        ext = Path(filename).suffix.lower()
        parsers = {
            ".pdf": self._parse_pdf,
            ".docx": self._parse_docx,
            ".txt": self._parse_txt,
        }
        parser = parsers.get(ext)
        if not parser:
            raise ValueError(f"Unsupported format: {ext}")
        return parser(file_path, filename)

    def count_pages(self, file_path: str, filename: str) -> int:
        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            with fitz.open(file_path) as doc:
                return len(doc)
        if ext in {".docx", ".txt"}:
            return 1 if self.parse(file_path, filename) else 0
        raise ValueError(f"Unsupported format: {ext}")

    def chunk(self, pages: list[PageContent]) -> list[TextChunk]:
        chunks: list[TextChunk] = []
        idx = 0
        for page in pages:
            texts = self.splitter.split_text(page.text)
            for text in texts:
                chunks.append(
                    TextChunk(
                        text=text,
                        page_number=page.page_number,
                        filename=page.filename,
                        chunk_index=idx,
                    )
                )
                idx += 1
        return chunks

    def build_preview(self, file_path: str, filename: str) -> list[PreviewPage]:
        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            return [
                PreviewPage(
                    text=page.text,
                    page_number=page.page_number,
                    filename=page.filename,
                    blocks=[PreviewBlock(kind="paragraph", text=page.text)],
                )
                for page in self._parse_pdf(file_path, filename)
            ]
        if ext == ".docx":
            return self._build_docx_preview(file_path, filename)
        if ext == ".txt":
            return self._build_txt_preview(file_path, filename)
        raise ValueError(f"Unsupported format: {ext}")

    def _parse_pdf(self, file_path: str, filename: str) -> list[PageContent]:
        try:
            return self._parse_pdf_with_fitz(file_path, filename)
        except OcrLimitError:
            raise
        except Exception:
            logger.warning(
                "PyMuPDF primary extraction failed, falling back to pypdf",
                extra={"document_name": filename},
                exc_info=True,
            )
            return self._parse_pdf_with_pypdf(file_path, filename)

    def _parse_pdf_with_fitz(self, file_path: str, filename: str) -> list[PageContent]:
        pages: list[PageContent] = []
        # Pages with no text layer but with an image: scans and photos of paper.
        scanned: list[int] = []
        with fitz.open(file_path) as doc:
            for i, page in enumerate(doc):
                text = page.get_text("text") or ""
                if text.strip():
                    pages.append(
                        PageContent(text=text, page_number=i + 1, filename=filename)
                    )
                elif _has_images(page):
                    scanned.append(i)
        if scanned:
            pages.extend(
                self._ocr_pages(file_path, filename, scanned, has_text_layer=bool(pages))
            )
            pages.sort(key=lambda p: p.page_number)
        return pages

    def _ocr_pages(
        self,
        file_path: str,
        filename: str,
        indexes: list[int],
        has_text_layer: bool,
    ) -> list[PageContent]:
        if not settings.OCR_ENABLED or _tessdata() is None:
            return []

        limit = settings.OCR_MAX_PAGES
        if len(indexes) > limit:
            if not has_text_layer:
                raise OcrLimitError(
                    f"it is a scan of {len(indexes)} pages, and text recognition is limited "
                    f"to {limit} pages per file. Split it into smaller files or upload "
                    "a PDF with selectable text"
                )
            # A text PDF with many image-only pages (diagrams, covers): read what
            # the limit allows instead of rejecting the whole document.
            logger.warning(
                "OCR limited to %d of %d image-only pages",
                limit,
                len(indexes),
                extra={"document_name": filename},
            )
            indexes = indexes[:limit]

        stat = os.stat(file_path)
        try:
            texts = _recognize_pages(
                file_path,
                stat.st_mtime_ns,
                stat.st_size,
                tuple(indexes),
                settings.OCR_LANGUAGES,
                settings.OCR_DPI,
            )
        except Exception:
            logger.warning("OCR failed", extra={"document_name": filename}, exc_info=True)
            return []

        return [
            PageContent(text=text, page_number=index + 1, filename=filename)
            for index, text in zip(indexes, texts, strict=True)
            if text.strip()
        ]

    def _parse_pdf_with_pypdf(self, file_path: str, filename: str) -> list[PageContent]:
        pages: list[PageContent] = []
        with open(file_path, "rb") as f:
            reader = pypdf.PdfReader(f)
            for i, page in enumerate(reader.pages):
                text = self._extract_pdf_page_text(page, filename, i + 1)
                if text.strip():
                    pages.append(
                        PageContent(text=text, page_number=i + 1, filename=filename)
                    )
        return pages

    def _extract_pdf_page_text(self, page, filename: str, page_number: int) -> str:
        extractors = [
            ("default", lambda: page.extract_text() or ""),
            ("layout", lambda: page.extract_text(extraction_mode="layout") or ""),
        ]

        for mode, extractor in extractors:
            try:
                return extractor()
            except Exception:
                logger.warning(
                    "PDF text extraction failed",
                    extra={
                        "document_name": filename,
                        "pdf_page_number": page_number,
                        "extraction_mode": mode,
                    },
                )

        logger.error(
            "Skipping unreadable PDF page",
            extra={
                "document_name": filename,
                "pdf_page_number": page_number,
            },
        )
        return ""

    def _parse_docx(self, file_path: str, filename: str) -> list[PageContent]:
        doc = _open_docx(file_path)
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        if text.strip():
            return [PageContent(text=text, page_number=1, filename=filename)]
        return []

    def _parse_txt(self, file_path: str, filename: str) -> list[PageContent]:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        if text.strip():
            return [PageContent(text=text, page_number=1, filename=filename)]
        return []

    def _build_docx_preview(self, file_path: str, filename: str) -> list[PreviewPage]:
        doc = _open_docx(file_path)
        blocks: list[PreviewBlock] = []

        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if not text:
                continue

            style_name = (paragraph.style.name if paragraph.style else "").lower()
            if style_name.startswith("heading"):
                level_text = "".join(ch for ch in style_name if ch.isdigit())
                level = int(level_text) if level_text else 1
                blocks.append(PreviewBlock(kind="heading", text=text, level=level))
            else:
                blocks.append(PreviewBlock(kind="paragraph", text=text))

        if not blocks:
            return []

        return [
            PreviewPage(
                text="\n\n".join(block.text for block in blocks),
                page_number=1,
                filename=filename,
                blocks=blocks,
            )
        ]

    def _build_txt_preview(self, file_path: str, filename: str) -> list[PreviewPage]:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()

        cleaned = text.strip()
        if not cleaned:
            return []

        paragraphs = [segment.strip() for segment in cleaned.split("\n\n") if segment.strip()]
        blocks = [PreviewBlock(kind="paragraph", text=segment) for segment in paragraphs] or [
            PreviewBlock(kind="paragraph", text=cleaned)
        ]

        return [
            PreviewPage(
                text=cleaned,
                page_number=1,
                filename=filename,
                blocks=blocks,
            )
        ]
