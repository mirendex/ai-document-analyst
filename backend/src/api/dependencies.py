import re

from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.repository import DocumentRepository
from src.database.session import get_db
from src.services.chat_service import ChatService
from src.services.document_processor import DocumentProcessor
from src.services.embedding_service import EmbeddingService
from src.services.isolated_parser import IsolatedParser
from src.services.vector_store import VectorStore

_embedding_service: EmbeddingService | None = None
_vector_store: VectorStore | None = None

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,100}$")


def get_session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id:
        raise HTTPException(status_code=400, detail="X-Session-ID header required")
    if not _SESSION_ID_RE.match(x_session_id):
        raise HTTPException(
            status_code=400,
            detail="X-Session-ID must be 3-100 alphanumeric characters, dashes, or underscores",
        )
    return x_session_id


def get_document_processor() -> DocumentProcessor:
    return DocumentProcessor()


def get_parser() -> IsolatedParser:
    return IsolatedParser()


def get_embedding_service() -> EmbeddingService:
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service


def get_vector_store(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> VectorStore:
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore(embedding_service)
    return _vector_store


async def get_repository(
    db: AsyncSession = Depends(get_db),
) -> DocumentRepository:
    return DocumentRepository(db)


def get_chat_service(
    vector_store: VectorStore = Depends(get_vector_store),
) -> ChatService:
    return ChatService(vector_store)
