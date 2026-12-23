from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

ConversationStage = Literal[
    "BROWSING",
    "CART_EDITING",
    "AWAITING_CLARIFICATION",
    "AWAITING_ORDER_CONFIRMATION",
    "AWAITING_HIGH_VALUE_CONFIRMATION",
    "ORDER_PLACED",
]


class AgentState(TypedDict, total=False):
    conversation_id: str
    user_id: str
    user_profile: dict[str, Any]
    preference_memory: dict[str, Any]
    messages: Annotated[list[BaseMessage], add_messages]
    user_input: str
    action: str | None  # optional explicit frontend action: confirm_order | confirm_high_value | cancel_confirmation | approve_replace_cart

    stage: ConversationStage
    current_intent: str
    restaurant_refs: list[dict[str, Any]]
    dish_refs: list[dict[str, Any]]
    explicit_constraints: dict[str, Any]  # explicit_max_budget, max_eta, max_spice, cuisine

    cart_context: dict[str, Any] | None
    pending_clarification: dict[str, Any] | None
    pending_confirmation: dict[str, Any] | None
    high_value_state: dict[str, Any] | None
    pending_cart_replacement: dict[str, Any] | None

    planned_tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    tool_trace: list[dict[str, Any]]
    routing_reason: str

    iteration_count: int
    tool_call_count: int
    model_retry_count: int
    started_at: float

    assistant_response: str
    error: dict[str, Any] | None
    turn_metrics: dict[str, Any]
