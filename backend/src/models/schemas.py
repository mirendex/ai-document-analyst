from datetime import datetime

from pydantic import BaseModel

from src.config import settings


class DocumentResponse(BaseModel):
    id: str
    filename: str
    file_size: int
    page_count: int
    chunk_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentPreviewPage(BaseModel):
    page_number: int
    text: str


class DocumentPreviewResponse(BaseModel):
    pages: list[DocumentPreviewPage]


class ChatRequest(BaseModel):
    question: str
    model: str = settings.CHAT_MODEL


class SourceInfo(BaseModel):
    file: str
    page: int
    text: str
