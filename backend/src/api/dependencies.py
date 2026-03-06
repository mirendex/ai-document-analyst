from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.repository import DocumentRepository
from src.database.session import get_db
from src.services.document_processor import DocumentProcessor


def get_session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id:
        raise HTTPException(status_code=400, detail="X-Session-ID header required")
    return x_session_id


def get_document_processor() -> DocumentProcessor:
    return DocumentProcessor()


async def get_repository(
    db: AsyncSession = Depends(get_db),
) -> DocumentRepository:
    return DocumentRepository(db)
