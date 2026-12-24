from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import build_agent_graph
from app.agent.llm import LLMRouter
from app.agent.mcp_client import InternalMCPClient
from app.core.exceptions import AppError
from app.db.models import Conversation, ConversationMessage, User
from app.schemas.chat import (
    ChatTurnResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationMessageItem,
    ConversationSummary,
)
from app.services.preference_service import get_safe_preference_context

EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def create_conversation(
    db: AsyncSession, user: User, *, title: str = "New Order"
) -> ConversationSummary:
    conv = Conversation(
        user_id=user.id,
        title=title.strip() or "New Order",
        stage="BROWSING",
        state_data={},
        version=1,
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        stage=conv.stage,  # type: ignore[arg-type]
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


async def list_conversations(
    db: AsyncSession, user: User
) -> ConversationListResponse:
    convs = (
        await db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc())
        )
    ).all()
    return ConversationListResponse(
        items=[
            ConversationSummary(
                id=c.id,
                title=c.title,
                stage=c.stage,  # type: ignore[arg-type]
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in convs
        ]
    )


async def get_conversation_detail(
    db: AsyncSession, user: User, *, conversation_id: UUID
) -> ConversationDetailResponse:
    conv = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    if conv is None:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    if conv.user_id != user.id:
        raise AppError(
            code="CONVERSATION_FORBIDDEN",
            message="You do not have access to this conversation",
            status_code=403,
        )

    msgs = (
        await db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at.asc())
        )
    ).all()
    state_data = conv.state_data or {}

    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        stage=conv.stage,  # type: ignore[arg-type]
        pending_confirmation=state_data.get("pending_confirmation"),
        explicit_constraints=state_data.get("explicit_constraints", {}),
        messages=[
            ConversationMessageItem(
                id=m.id,
                role=m.role,  # type: ignore[arg-type]
                content=m.content,
                tool_calls=m.tool_calls,
                turn_metrics=m.turn_metrics,
                created_at=m.created_at,
            )
            for m in msgs
        ],
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


async def run_chat_turn(
    db: AsyncSession,
    user: User,
    *,
    conversation_id: UUID,
    user_message: str,
    bearer_token: str,
    action: str | None = None,
    llm_router: LLMRouter | None = None,
    mcp_url: str | None = None,
    emit_event: EventSink | None = None,
) -> ChatTurnResponse:
    # Lock conversation row to serialize concurrent turns and protect confirmation state.
    conv = await db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update()
    )
    if conv is None:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    if conv.user_id != user.id:
        raise AppError(
            code="CONVERSATION_FORBIDDEN",
            message="You do not have access to this conversation",
            status_code=403,
        )

    history_rows = (
        await db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at.asc())
        )
    ).all()

    lc_messages: list[BaseMessage] = []
    for row in history_rows[-12:]:
        if row.role == "user":
            lc_messages.append(HumanMessage(content=row.content))
        elif row.role == "assistant":
            lc_messages.append(AIMessage(content=row.content))
    lc_messages.append(HumanMessage(content=user_message))

    prefs = await get_safe_preference_context(db, user)
    mcp_client = InternalMCPClient(bearer_token=bearer_token, mcp_url=mcp_url)
    mcp_tools = await mcp_client.list_tools()

    router = llm_router or LLMRouter()
    graph = build_agent_graph(
        llm_router=router,
        mcp_client=mcp_client,
        mcp_tools_cache=mcp_tools,
        emit_event=emit_event,
    )

    saved_state = conv.state_data or {}
    initial_state = {
        "conversation_id": str(conv.id),
        "user_id": str(user.id),
        "user_profile": {
            "city": user.city,
            "diet": user.diet,
            "allergens": list(user.allergens) if isinstance(user.allergens, list) else [],
            "default_budget": user.default_budget,
            "preferred_language": user.preferred_language,
        },
        "preference_memory": prefs,
        "messages": lc_messages,
        "user_input": user_message,
        "action": action,
        "stage": conv.stage,
        "restaurant_refs": saved_state.get("restaurant_refs", []),
        "dish_refs": saved_state.get("dish_refs", []),
        "explicit_constraints": saved_state.get("explicit_constraints", {}),
        "cart_context": saved_state.get("cart_context"),
        "pending_clarification": saved_state.get("pending_clarification"),
        "pending_confirmation": saved_state.get("pending_confirmation"),
        "high_value_state": saved_state.get("high_value_state"),
        "pending_cart_replacement": saved_state.get("pending_cart_replacement"),
    }

    final_state = await graph.ainvoke(initial_state)

    assistant_text = final_state.get("assistant_response") or "I processed your request."
    new_stage = final_state.get("stage", conv.stage)
    tool_trace = final_state.get("tool_trace", [])
    turn_metrics = final_state.get("turn_metrics", {})

    conv.stage = new_stage
    conv.version += 1
    conv.updated_at = _utc_now()
    conv.state_data = {
        "restaurant_refs": final_state.get("restaurant_refs", []),
        "dish_refs": final_state.get("dish_refs", []),
        "explicit_constraints": final_state.get("explicit_constraints", {}),
        "cart_context": final_state.get("cart_context"),
        "pending_clarification": final_state.get("pending_clarification"),
        "pending_confirmation": final_state.get("pending_confirmation"),
        "high_value_state": final_state.get("high_value_state"),
        "pending_cart_replacement": final_state.get("pending_cart_replacement"),
    }

    user_row = ConversationMessage(
        conversation_id=conv.id,
        role="user",
        content=user_message,
    )
    assistant_row = ConversationMessage(
        conversation_id=conv.id,
        role="assistant",
        content=assistant_text,
        tool_calls=tool_trace or None,
        turn_metrics=turn_metrics or None,
    )
    db.add_all([user_row, assistant_row])
    await db.commit()
    await db.refresh(assistant_row)

    return ChatTurnResponse(
        conversation_id=conv.id,
        message_id=assistant_row.id,
        stage=new_stage,
        assistant_response=assistant_text,
        tool_trace=tool_trace,
        pending_confirmation=final_state.get("pending_confirmation"),
        turn_metrics=turn_metrics,
    )
