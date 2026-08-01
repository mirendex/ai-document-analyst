import logging
from dataclasses import dataclass
from pathlib import Path

import fitz
import pypdf
from docx import Document as DocxDocument
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import settings

logger = logging.getLogger(__name__)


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
        except Exception:
            logger.warning(
                "PyMuPDF primary extraction failed, falling back to pypdf",
                extra={"document_name": filename},
                exc_info=True,
            )
            return self._parse_pdf_with_pypdf(file_path, filename)

    def _parse_pdf_with_fitz(self, file_path: str, filename: str) -> list[PageContent]:
        pages: list[PageContent] = []
        with fitz.open(file_path) as doc:
            for i, page in enumerate(doc):
                text = page.get_text("text") or ""
                if text.strip():
                    pages.append(
                        PageContent(text=text, page_number=i + 1, filename=filename)
                    )
        return pages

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
        doc = DocxDocument(file_path)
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
        doc = DocxDocument(file_path)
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
