from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from src.config import settings


class DocumentResponse(BaseModel):
    id: str
    filename: str
    file_size: int
    page_count: int
    chunk_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentPreviewBlock(BaseModel):
    kind: str
    text: str
    level: int | None = None


class DocumentPreviewPage(BaseModel):
    page_number: int
    text: str
    blocks: list[DocumentPreviewBlock] = Field(default_factory=list)


class DocumentPreviewResponse(BaseModel):
    pages: list[DocumentPreviewPage]


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    model: str = settings.CHAT_MODEL

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped

    @field_validator("model")
    @classmethod
    def model_must_be_available(cls, value: str) -> str:
        if value not in settings.AVAILABLE_MODELS:
            raise ValueError(f"model must be one of {settings.AVAILABLE_MODELS}")
        return value


class SourceInfo(BaseModel):
    file: str
    page: int
    text: str
