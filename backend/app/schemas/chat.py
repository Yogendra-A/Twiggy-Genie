from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agent.state import ConversationStage

ChatActionType = Literal[
    "confirm_order",
    "confirm_high_value",
    "cancel_confirmation",
    "approve_replace_cart",
]


class CreateConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="New Order", min_length=1, max_length=160)


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    stage: ConversationStage
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationSummary]


class ConversationMessageItem(BaseModel):
    id: UUID
    role: Literal["user", "assistant", "tool"]
    content: str
    tool_calls: list[dict[str, Any]] | None = None
    turn_metrics: dict[str, Any] | None = None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    id: UUID
    title: str
    stage: ConversationStage
    pending_confirmation: dict[str, Any] | None = None
    explicit_constraints: dict[str, Any] = Field(default_factory=dict)
    messages: list[ConversationMessageItem]
    created_at: datetime
    updated_at: datetime


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    action: ChatActionType | None = None
    stream: bool = True


class ChatTurnResponse(BaseModel):
    conversation_id: UUID
    message_id: UUID
    stage: ConversationStage
    assistant_response: str
    tool_trace: list[dict[str, Any]]
    pending_confirmation: dict[str, Any] | None = None
    turn_metrics: dict[str, Any]
