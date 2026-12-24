import asyncio
from collections.abc import AsyncIterator
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer_scheme, get_current_user
from app.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import chat_rate_limiter
from app.db.models import User
from app.db.session import AsyncSessionLocal, get_db
from app.schemas.chat import (
    ChatTurnResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummary,
    CreateConversationRequest,
    SendMessageRequest,
)
from app.services.chat_service import (
    create_conversation,
    get_conversation_detail,
    list_conversations,
    run_chat_turn,
)

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse_frame(event_type: str, data: dict[str, Any]) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_chat_conversation(
    payload: CreateConversationRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    return await create_conversation(
        db, current_user, title=payload.title if payload else "New Order"
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_chat_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationListResponse:
    return await list_conversations(db, current_user)


@router.get(
    "/conversations/{conversation_id}", response_model=ConversationDetailResponse
)
async def get_chat_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetailResponse:
    return await get_conversation_detail(
        db, current_user, conversation_id=conversation_id
    )


@router.post("/conversations/{conversation_id}/messages")
async def send_chat_message(
    conversation_id: UUID,
    payload: SendMessageRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if credentials is None:
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Missing bearer token",
            status_code=401,
        )
    bearer_token = credentials.credentials
    settings = get_settings()
    chat_rate_limiter.check(
        key=str(current_user.id),
        max_requests=settings.chat_rate_limit_max_requests,
        window_seconds=settings.chat_rate_limit_window_seconds,
    )

    if not payload.stream:
        turn = await run_chat_turn(
            db,
            current_user,
            conversation_id=conversation_id,
            user_message=payload.message,
            bearer_token=bearer_token,
            action=payload.action,
        )
        return JSONResponse(status_code=200, content=turn.model_dump(mode="json"))

    # Pre-check conversation ownership before opening SSE stream
    await get_conversation_detail(db, current_user, conversation_id=conversation_id)

    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def _emit(event_type: str, data: dict[str, Any]) -> None:
        await queue.put((event_type, data))

    async def _execute_turn() -> None:
        try:
            await _emit(
                "message_start",
                {"conversation_id": str(conversation_id)},
            )
            async with AsyncSessionLocal() as task_db:
                user_in_task = await task_db.get(User, current_user.id)
                assert user_in_task is not None
                turn = await run_chat_turn(
                    task_db,
                    user_in_task,
                    conversation_id=conversation_id,
                    user_message=payload.message,
                    bearer_token=bearer_token,
                    action=payload.action,
                    emit_event=_emit,
                )
            await _emit("text_delta", {"delta": turn.assistant_response})
            await _emit("usage", turn.turn_metrics)
            await _emit(
                "done",
                {
                    "conversation_id": str(turn.conversation_id),
                    "message_id": str(turn.message_id),
                    "stage": turn.stage,
                },
            )
        except AppError as exc:
            await _emit("error", {"code": exc.code, "message": exc.message})
        except Exception:
            import logging

            logging.getLogger(__name__).exception("Unhandled chat execution error")
            await _emit(
                "error",
                {"code": "CHAT_EXECUTION_ERROR", "message": "Failed to process message"},
            )
        finally:
            await queue.put(None)

    # Shield turn execution so client disconnect does not abort mid-transaction or cause replays.
    asyncio.create_task(_execute_turn())

    async def _event_stream() -> AsyncIterator[str]:
        while True:
            item = await queue.get()
            if item is None:
                break
            if await request.is_disconnected():
                break
            event_type, data = item
            yield _sse_frame(event_type, data)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
