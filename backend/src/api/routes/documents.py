import logging
import os
import uuid

import anyio
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse

from src.api.dependencies import (
    get_document_processor,
    get_parser,
    get_repository,
    get_session_id,
    get_vector_store,
)
from src.config import settings
from src.database.repository import DocumentRepository
from src.models.db_models import Document
from src.models.schemas import (
    DocumentPreviewBlock,
    DocumentPreviewPage,
    DocumentPreviewResponse,
    DocumentResponse,
)
from src.services import daily_budget
from src.services.document_processor import DocumentProcessor
from src.services.embedding_service import EmbeddingUnavailableError
from src.services.isolated_parser import IsolatedParser
from src.services.session_cleanup import delete_session_data
from src.services.vector_store import EmbeddingDimensionMismatchError, VectorStore

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/upload", response_model=list[DocumentResponse])
async def upload_files(
    files: list[UploadFile],
    session_id: str = Depends(get_session_id),
    processor: DocumentProcessor = Depends(get_document_processor),
    parser: IsolatedParser = Depends(get_parser),
    repo: DocumentRepository = Depends(get_repository),
    vector_store: VectorStore = Depends(get_vector_store),
):
    existing = await repo.get_by_session(session_id)
    if len(existing) + len(files) > settings.MAX_FILES_PER_SESSION:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {settings.MAX_FILES_PER_SESSION} files per session",
        )

    upload_dir = os.path.join(settings.UPLOAD_DIR, session_id)
    os.makedirs(upload_dir, exist_ok=True)
    results: list[Document] = []

    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024

    for file in files:
        safe_filename = os.path.basename((file.filename or "").replace("\\", "/"))
        error = processor.validate_file(safe_filename, file.size or 0)
        if error:
            raise HTTPException(status_code=400, detail=error)

        doc_id = str(uuid.uuid4())
        file_path = os.path.join(upload_dir, f"{doc_id}_{safe_filename}")

        content = await file.read(max_bytes + 1)
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"File too large. Maximum: {settings.MAX_FILE_SIZE_MB}MB",
            )
        if not content:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{safe_filename} arrived empty (0 bytes). On a phone, save the file "
                    "to the device first (not straight from Google Drive or a messenger) "
                    "and try again."
                ),
            )
        if settings.MAX_STORAGE_MB:
            stored = await repo.total_size()
            if stored + len(content) > settings.MAX_STORAGE_MB * 1024 * 1024:
                logger.warning("Upload storage is full: %d bytes", stored)
                raise HTTPException(
                    status_code=503, detail="Upload storage is full. Please try again later."
                )
        await anyio.Path(file_path).write_bytes(content)

        try:
            page_count, chunks = await parser.extract(file_path, safe_filename)
            if not chunks:
                raise ValueError(
                    "no text found. If it is a scan or a photo, the text could not be "
                    "recognized; upload a clearer scan, a PDF with selectable text, DOCX or TXT"
                )
            daily_budget.chunks.spend(len(chunks), settings.DAILY_CHUNK_LIMIT)
            await vector_store.add_chunks(session_id, doc_id, chunks)

            doc = Document(
                id=doc_id,
                session_id=session_id,
                filename=safe_filename,
                file_size=len(content),
                page_count=page_count,
                chunk_count=len(chunks),
                file_path=file_path,
            )
            await repo.create(doc)
            results.append(doc)
        except Exception as e:
            logger.exception("Failed to process %s", safe_filename)
            if os.path.exists(file_path):
                os.remove(file_path)
            vector_store.delete_document(session_id, doc_id)
            status_code, detail = _upload_error(safe_filename, e)
            raise HTTPException(status_code=status_code, detail=detail) from e

    return results


def _upload_error(filename: str, exc: Exception) -> tuple[int, str]:
    """Map a processing failure to a status and a message that is safe to show.

    The raw exception goes to the log only: parser and provider errors can carry
    file paths, request ids or account details.
    """
    if isinstance(exc, EmbeddingDimensionMismatchError):
        return 409, (
            "This session was indexed with a different embedding model. "
            "Clear the session and upload the files again."
        )
    if isinstance(exc, daily_budget.DailyLimitError):
        return 429, "The daily upload limit of this demo is reached. Please come back tomorrow."
    if isinstance(exc, EmbeddingUnavailableError):
        return 503, "The embedding service is unavailable. Please try again in a moment."
    if isinstance(exc, ValueError):
        # Raised by DocumentProcessor with a message written for the user.
        return 422, f"Failed to process {filename}: {exc}"
    return 422, f"Failed to process {filename}. The file may be damaged or password-protected."


@router.get("/documents", response_model=list[DocumentResponse])
async def list_documents(
    session_id: str = Depends(get_session_id),
    repo: DocumentRepository = Depends(get_repository),
):
    return await repo.get_by_session(session_id)


@router.get("/documents/{doc_id}/file")
async def get_document_file(
    doc_id: str,
    session_id: str = Depends(get_session_id),
    repo: DocumentRepository = Depends(get_repository),
):
    doc = await repo.get_by_id(doc_id)
    if not doc or doc.session_id != session_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(doc.file_path, filename=doc.filename)


@router.get("/documents/{doc_id}/content", response_model=DocumentPreviewResponse)
async def get_document_content(
    doc_id: str,
    session_id: str = Depends(get_session_id),
    repo: DocumentRepository = Depends(get_repository),
    parser: IsolatedParser = Depends(get_parser),
):
    doc = await repo.get_by_id(doc_id)
    if not doc or doc.session_id != session_id:
        raise HTTPException(status_code=404, detail="Document not found")

    pages = await parser.preview(doc.file_path, doc.filename)
    return DocumentPreviewResponse(
        pages=[
            DocumentPreviewPage(
                page_number=page.page_number,
                text=page.text,
                blocks=[
                    DocumentPreviewBlock(kind=block.kind, text=block.text, level=block.level)
                    for block in page.blocks
                ],
            )
            for page in pages
        ]
    )


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    session_id: str = Depends(get_session_id),
    repo: DocumentRepository = Depends(get_repository),
    vector_store: VectorStore = Depends(get_vector_store),
):
    doc = await repo.get_by_id(doc_id)
    if not doc or doc.session_id != session_id:
        raise HTTPException(status_code=404, detail="Document not found")
    if os.path.exists(doc.file_path):
        os.remove(doc.file_path)
    vector_store.delete_document(session_id, doc_id)
    await repo.delete_by_id(doc_id)
    return {"status": "deleted"}


@router.delete("/session")
async def clear_session(
    session_id: str = Depends(get_session_id),
    repo: DocumentRepository = Depends(get_repository),
    vector_store: VectorStore = Depends(get_vector_store),
):
    count = await delete_session_data(session_id, repo, vector_store)
    return {"status": "cleared", "deleted_count": count}
