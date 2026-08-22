from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    OPENROUTER_API_KEY: str = ""
    CHAT_MODEL: str = "google/gemini-3-flash-preview"
    EMBEDDING_MODEL: str = "qwen/qwen3-embedding-8b"
    LOCAL_EMBEDDING_DIM: int = 256
    CHROMA_HOST: str = ""
    CHROMA_PORT: int = 8000
    CHROMA_SSL: bool = False
    CHROMA_PATH: str = "./data/chroma"
    SQLITE_PATH: str = "./data/db.sqlite"
    UPLOAD_DIR: str = "./data/uploads"
    MAX_FILE_SIZE_MB: int = 50
    MAX_FILES_PER_SESSION: int = 15
    MAX_CHUNKS_FOR_CONTEXT: int = 5
    MIN_RELEVANCE_SCORE: float = 0.7
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 100
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000"
    # Left empty on purpose: it defaults to exactly the configured CHAT_MODEL.
    # Set it explicitly (comma-separated) only if you want to allow several.
    AVAILABLE_MODELS: tuple[str, ...] = ()

    model_config = {
        "env_file": (ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @model_validator(mode="after")
    def _default_available_models(self) -> "Settings":
        if not self.AVAILABLE_MODELS:
            self.AVAILABLE_MODELS = (self.CHAT_MODEL,)
        return self


settings = Settings()
