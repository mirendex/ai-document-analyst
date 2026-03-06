from dataclasses import dataclass
from pathlib import Path

import pypdf
from docx import Document as DocxDocument
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import settings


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


class DocumentProcessor:
    SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx"}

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

    def _parse_pdf(self, file_path: str, filename: str) -> list[PageContent]:
        pages: list[PageContent] = []
        with open(file_path, "rb") as f:
            reader = pypdf.PdfReader(f)
            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if text.strip():
                    pages.append(
                        PageContent(text=text, page_number=i + 1, filename=filename)
                    )
        return pages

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
