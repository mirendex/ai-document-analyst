from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import chromadb
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.api.dependencies import (
    get_embedding_service,
    get_vector_store,
)
from src.database.repository import DocumentRepository
from src.database.session import get_db
from src.models.db_models import Base
from src.services.embedding_service import EmbeddingService
from src.services.vector_store import VectorStore

# Deliberately not a real provider id: tests assert behaviour, not catalogue.
TEST_MODEL = "test/model"


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest.fixture
def repo(db_session):
    return DocumentRepository(db_session)


@pytest.fixture
def mock_embedding_service():
    svc = MagicMock(spec=EmbeddingService)
    svc.embed_texts = AsyncMock(side_effect=lambda texts: [[0.1] * 1536 for _ in texts])
    svc.embed_query = AsyncMock(return_value=[0.1] * 1536)
    return svc


@pytest.fixture
def vector_store(mock_embedding_service, tmp_path):
    chroma_client = chromadb.EphemeralClient()
    store = VectorStore.__new__(VectorStore)
    store.client = chroma_client
    store.embedding_service = mock_embedding_service
    return store


@pytest.fixture
def tmp_upload_dir(tmp_path):
    d = tmp_path / "uploads"
    d.mkdir()
    return str(d)


@pytest_asyncio.fixture
async def client(db_session, vector_store, tmp_upload_dir, monkeypatch):
    from src.config import settings as _settings
    monkeypatch.setattr(_settings, "UPLOAD_DIR", tmp_upload_dir)
    # Tests must not depend on any real model id, which would rot.
    monkeypatch.setattr(_settings, "CHAT_MODEL", TEST_MODEL)
    monkeypatch.setattr(_settings, "AVAILABLE_MODELS", (TEST_MODEL,))

    from main import app

    async def override_get_db():
        yield db_session

    def override_get_vector_store():
        return vector_store

    svc = MagicMock(spec=EmbeddingService)
    svc.embed_texts = AsyncMock(side_effect=lambda texts: [[0.1] * 1536 for _ in texts])
    svc.embed_query = AsyncMock(return_value=[0.1] * 1536)

    def override_get_embedding_service():
        return svc

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_vector_store] = override_get_vector_store
    app.dependency_overrides[get_embedding_service] = override_get_embedding_service

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c

    app.dependency_overrides.clear()
