from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    OPENROUTER_API_KEY: str = ""
    CHAT_MODEL: str = "google/gemini-2.5-flash"
    EMBEDDING_MODEL: str = "qwen/qwen3-embedding-8b"
    CHROMA_PATH: str = "./data/chroma"
    SQLITE_PATH: str = "./data/db.sqlite"
    UPLOAD_DIR: str = "./data/uploads"
    MAX_FILE_SIZE_MB: int = 50
    MAX_FILES_PER_SESSION: int = 5
    MAX_CHUNKS_FOR_CONTEXT: int = 5
    MIN_RELEVANCE_SCORE: float = 0.7
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 100
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
