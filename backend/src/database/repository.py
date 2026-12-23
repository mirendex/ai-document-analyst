from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.db_models import Document


class DocumentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, doc: Document) -> Document:
        self.db.add(doc)
        await self.db.commit()
        await self.db.refresh(doc)
        return doc

    async def get_by_session(self, session_id: str) -> list[Document]:
        result = await self.db.execute(
            select(Document)
            .where(Document.session_id == session_id)
            .order_by(Document.created_at)
        )
        return list(result.scalars().all())

    async def get_by_id(self, doc_id: str) -> Document | None:
        result = await self.db.execute(
            select(Document).where(Document.id == doc_id)
        )
        return result.scalar_one_or_none()

    async def total_size(self) -> int:
        result = await self.db.execute(select(func.coalesce(func.sum(Document.file_size), 0)))
        return result.scalar_one()

    async def sessions_idle_since(self, cutoff: datetime) -> list[str]:
        """Sessions whose last upload is older than cutoff."""
        result = await self.db.execute(
            select(Document.session_id)
            .group_by(Document.session_id)
            .having(func.max(Document.created_at) < cutoff)
        )
        return list(result.scalars().all())

    async def delete_by_id(self, doc_id: str) -> bool:
        result = await self.db.execute(
            delete(Document).where(Document.id == doc_id)
        )
        await self.db.commit()
        return result.rowcount > 0

    async def delete_by_session(self, session_id: str) -> int:
        result = await self.db.execute(
            delete(Document).where(Document.session_id == session_id)
        )
        await self.db.commit()
        return result.rowcount
