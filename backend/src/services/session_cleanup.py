"""Removes sessions nobody can open any more.

The browser keeps the session id only while its tab is open, so uploads of old
sessions are unreachable and would only fill the disk.
"""

import asyncio
import logging
import os
import shutil
from datetime import UTC, datetime, timedelta

import anyio

from src.config import settings
from src.database.repository import DocumentRepository
from src.services.vector_store import VectorStore

logger = logging.getLogger(__name__)

_INTERVAL_SECONDS = 3600


async def delete_session_data(
    session_id: str, repo: DocumentRepository, vector_store: VectorStore
) -> int:
    """Delete files, vectors and records of one session; return the number of documents."""
    for doc in await repo.get_by_session(session_id):
        if os.path.exists(doc.file_path):
            os.remove(doc.file_path)
    await anyio.to_thread.run_sync(vector_store.delete_session, session_id)
    session_dir = os.path.join(settings.UPLOAD_DIR, session_id)
    if os.path.exists(session_dir):
        shutil.rmtree(session_dir)
    return await repo.delete_by_session(session_id)


async def delete_expired_sessions(repo: DocumentRepository, vector_store: VectorStore) -> int:
    if not settings.SESSION_TTL_HOURS:
        return 0
    cutoff = datetime.now(UTC) - timedelta(hours=settings.SESSION_TTL_HOURS)
    expired = await repo.sessions_idle_since(cutoff)
    for session_id in expired:
        await delete_session_data(session_id, repo, vector_store)
    return len(expired)


async def cleanup_loop(session_factory, get_store) -> None:
    while True:
        try:
            async with session_factory() as db:
                count = await delete_expired_sessions(DocumentRepository(db), get_store())
            if count:
                logger.info("Deleted %d expired session(s)", count)
        except Exception:
            logger.exception("Session cleanup failed")
        await asyncio.sleep(_INTERVAL_SECONDS)
