from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

from src.api.dependencies import get_chat_service, get_session_id
from src.models.schemas import ChatRequest
from src.services.chat_service import ChatService

router = APIRouter()


def resolve_stream_session_id(
    x_session_id: str | None = Header(default=None),
    session_id: str | None = Query(default=None),
) -> str:
    resolved_session_id = x_session_id or session_id
    if not resolved_session_id:
        raise HTTPException(status_code=400, detail="X-Session-ID header or session_id query parameter required")
    return resolved_session_id


@router.post("/chat")
async def chat(
    request: ChatRequest,
    session_id: str = Depends(get_session_id),
    chat_service: ChatService = Depends(get_chat_service),
):
    return StreamingResponse(
        chat_service.stream_answer(session_id, request.question, request.model),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/chat/stream")
async def chat_stream(
    question: str,
    model: str,
    session_id: str = Depends(resolve_stream_session_id),
    chat_service: ChatService = Depends(get_chat_service),
):
    return StreamingResponse(
        chat_service.stream_answer(session_id, question, model),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
