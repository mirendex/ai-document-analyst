import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.dependencies import get_embedding_service, get_vector_store
from src.api.routes import chat, documents
from src.config import settings
from src.database.session import async_session_factory, init_db
from src.services.session_cleanup import cleanup_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    missing = settings.missing_required()
    if missing:
        raise RuntimeError(
            "Missing required configuration: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and set them. Current model ids are "
            "listed at https://openrouter.ai/models"
        )
    await init_db()
    cleanup = asyncio.create_task(
        cleanup_loop(async_session_factory, lambda: get_vector_store(get_embedding_service()))
    )
    yield
    cleanup.cancel()


app = FastAPI(title="AI Document Analyst", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router)
app.include_router(chat.router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/config")
async def client_config():
    """Runtime configuration for the client.

    The server owns these values. The frontend renders whatever it gets back,
    so a deployment changes behaviour by editing .env and restarting, with no
    rebuild and no second copy of the model list to keep in sync.
    """
    return {
        "available_models": list(settings.AVAILABLE_MODELS),
        "default_model": settings.CHAT_MODEL,
        "max_files_per_session": settings.MAX_FILES_PER_SESSION,
        "max_file_size_mb": settings.MAX_FILE_SIZE_MB,
    }
