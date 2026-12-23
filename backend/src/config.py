from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    OPENROUTER_API_KEY: str = ""
    # No default model id on purpose. Model ids are retired and renamed often,
    # so a value baked in here would quietly become invalid and fail at the
    # provider instead of at startup. Pick a current one from
    # https://openrouter.ai/models and set it in .env.
    CHAT_MODEL: str = ""
    EMBEDDING_MODEL: str = ""
    LOCAL_EMBEDDING_DIM: int = 256
    CHROMA_HOST: str = ""
    CHROMA_PORT: int = 8000
    CHROMA_SSL: bool = False
    CHROMA_PATH: str = "./data/chroma"
    SQLITE_PATH: str = "./data/db.sqlite"
    UPLOAD_DIR: str = "./data/uploads"
    MAX_FILE_SIZE_MB: int = 50
    MAX_FILES_PER_SESSION: int = 15

    # Uploaded files are read in a child process with these limits.
    PARSE_TIMEOUT_SECONDS: int = 240
    PARSE_MEMORY_MB: int = 1024
    PARSE_CONCURRENCY: int = 2
    MAX_CHUNKS_PER_FILE: int = 10000

    # Limits for the whole deployment, all visitors together. 0 turns one off.
    DAILY_QUESTION_LIMIT: int = 1000
    DAILY_CHUNK_LIMIT: int = 20000
    MAX_STORAGE_MB: int = 5000
    # A session is deleted this long after its last upload.
    SESSION_TTL_HOURS: int = 24

    # Text recognition for scanned PDF pages (pages with an image and no text
    # layer). Needs Tesseract on the host: the Docker image installs it with
    # English. For more languages install e.g. tesseract-ocr-rus and set
    # OCR_LANGUAGES=eng+rus.
    OCR_ENABLED: bool = True
    OCR_LANGUAGES: str = "eng"
    OCR_DPI: int = 200
    OCR_MAX_PAGES: int = 50
    # Larger pages are recognized at a lower resolution. 20 million pixels is
    # an A2 sheet at 200 DPI.
    OCR_MAX_PIXELS: int = 20_000_000

    MAX_CHUNKS_FOR_CONTEXT: int = 5
    MIN_RELEVANCE_SCORE: float = 0.7
    # Hybrid search: how many candidates each of vector and keyword search
    # brings before the two rankings are fused, and how much of a question's
    # rare words a keyword-only hit must contain to be passed to the model.
    SEARCH_CANDIDATES: int = 20
    KEYWORD_MIN_COVERAGE: float = 0.6
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 100
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000"
    # Models a client may request. Left empty, it becomes exactly CHAT_MODEL
    # and the picker disappears. List several (comma-separated) to offer a
    # choice; a public deployment capping spend usually wants just the one.
    AVAILABLE_MODELS: tuple[str, ...] = ()

    model_config = {
        "env_file": (ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @model_validator(mode="after")
    def _reconcile_models(self) -> "Settings":
        if not self.AVAILABLE_MODELS and self.CHAT_MODEL:
            self.AVAILABLE_MODELS = (self.CHAT_MODEL,)
        # A deployment that pins AVAILABLE_MODELS but forgets CHAT_MODEL would
        # otherwise default to a model it has just disallowed.
        if self.AVAILABLE_MODELS and self.CHAT_MODEL not in self.AVAILABLE_MODELS:
            self.CHAT_MODEL = self.AVAILABLE_MODELS[0]
        return self

    def missing_required(self) -> list[str]:
        """Settings with no sensible default, checked at startup."""
        return [
            name
            for name, value in (
                ("OPENROUTER_API_KEY", self.OPENROUTER_API_KEY),
                ("CHAT_MODEL", self.CHAT_MODEL),
                ("EMBEDDING_MODEL", self.EMBEDDING_MODEL),
            )
            if not value
        ]


settings = Settings()
