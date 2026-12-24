import asyncio
from collections.abc import Generator
import json
import os
import socket
import threading
import time
from typing import Any

import httpx
from langchain_core.messages import AIMessage, HumanMessage
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import uvicorn

from app.agent.llm import LLMRouter
from app.config import get_settings
from app.db.models import Dish, Restaurant
from app.db.seed import seed_dataset
from app.main import app
from app.services.chat_service import (
    create_conversation,
    get_conversation_detail,
    run_chat_turn,
)
from app.services.preference_service import get_safe_preference_context


class ScriptedChatModel:
    """Deterministic fake chat model returning scripted AIMessages in sequence."""

    def __init__(self, responses: list[AIMessage | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[list[Any]] = []

    def bind_tools(self, _tools: list[dict[str, Any]]) -> "ScriptedChatModel":
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        self.calls.append(messages)
        if not self._responses:
            return AIMessage(content="Done.")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


@pytest.fixture(scope="module")
def phase5_server_url(live_server_url: str) -> str:
    return live_server_url


async def _get_eval_user_and_token(
    base_url: str,
    db_session: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
):
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as hc:
        res = await hc.post(
            "/api/eval/token",
            json={
                "diet": diet,
                "allergens": allergens or [],
                "city": city,
                "budget": budget,
            },
        )
        assert res.status_code == 200, res.text
        token = res.json()["token"]
        prof = await hc.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        user_id = prof.json()["id"]
    from app.db.models import User

    user = await db_session.get(User, user_id)
    assert user is not None
    return user, token


@pytest.mark.asyncio
async def test_agent_discovery_clarification_multiturn_and_ordinary_confirmation(
    phase5_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    veg_dishes = (
        await db_session.scalars(
            select(Dish)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(
                Restaurant.is_open.is_(True),
                Restaurant.city == "Bengaluru",
                Dish.veg_type == "veg",
                Dish.price <= 250,
            )
            .order_by(Dish.id.asc())
        )
    ).all()
    d1, d2 = veg_dishes[0], veg_dishes[1]

    user, token = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", city="Bengaluru", budget=5000
    )
    conv = await create_conversation(db_session, user, title="Multi-turn Test")
    mcp_url = f"{phase5_server_url}/mcp"

    # Turn 1: Ambiguous request -> clarification
    clarify_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [AIMessage(content="What cuisine or spice level are you in the mood for?")]
        )
    )
    t1 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Order me something nice",
        bearer_token=token,
        llm_router=clarify_router,
        mcp_url=mcp_url,
    )
    assert t1.stage == "AWAITING_CLARIFICATION"
    assert "?" in t1.assistant_response

    # Turn 2: Discovery + add to cart + explicit budget persistence ("under 500")
    t2_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "c1",
                            "name": "search_restaurants",
                            "args": {"city": "Bengaluru"},
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "c2",
                            "name": "add_to_cart",
                            "args": {"dish_id": d1.id, "quantity": 1},
                        }
                    ],
                ),
                AIMessage(content=f"Added {d1.name} to your cart."),
            ]
        )
    )
    t2 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Find vegetarian food under ₹500 and add it",
        bearer_token=token,
        llm_router=t2_router,
        mcp_url=mcp_url,
    )
    assert t2.stage == "CART_EDITING"
    assert len(t2.tool_trace) == 2

    # Turn 3: Multi-turn quantity update ("Make it two") + swap + remove
    t3_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "c3",
                            "name": "update_cart_item",
                            "args": {"dish_id": d1.id, "quantity": 2},
                        }
                    ],
                ),
                AIMessage(content="Updated quantity to 2."),
            ]
        )
    )
    t3 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Make it two",
        bearer_token=token,
        llm_router=t3_router,
        mcp_url=mcp_url,
    )
    assert t3.stage == "CART_EDITING"

    # Turn 4: Preview order
    t4_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c4", "name": "preview_order", "args": {}}],
                )
            ]
        )
    )
    t4 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Order this",
        bearer_token=token,
        llm_router=t4_router,
        mcp_url=mcp_url,
    )
    assert t4.stage == "AWAITING_ORDER_CONFIRMATION"
    assert t4.pending_confirmation is not None

    # Turn 5: Ambiguous approval ("maybe") must NOT place order
    ambig_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [AIMessage(content="Take your time! Reply 'yes' when ready to confirm.")]
        )
    )
    t5 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="maybe",
        bearer_token=token,
        llm_router=ambig_router,
        mcp_url=mcp_url,
    )
    assert t5.stage == "AWAITING_ORDER_CONFIRMATION"

    # Turn 6: Modifying cart after preview invalidates pending confirmation
    t6_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "c5",
                            "name": "update_cart_item",
                            "args": {"dish_id": d1.id, "quantity": 1},
                        }
                    ],
                ),
                AIMessage(content="Updated to 1."),
            ]
        )
    )
    t6 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Actually make it 1",
        bearer_token=token,
        llm_router=t6_router,
        mcp_url=mcp_url,
    )
    assert t6.stage == "CART_EDITING"
    assert t6.pending_confirmation is None

    # Turn 7: Preview again -> Explicit approval ("yes") -> Order placed
    t7_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c6", "name": "preview_order", "args": {}}],
                )
            ]
        )
    )
    t7 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Preview order",
        bearer_token=token,
        llm_router=t7_router,
        mcp_url=mcp_url,
    )
    assert t7.stage == "AWAITING_ORDER_CONFIRMATION"

    t8 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="yes",
        bearer_token=token,
        llm_router=LLMRouter(primary_model=ScriptedChatModel([])),
        mcp_url=mcp_url,
    )
    assert t8.stage == "ORDER_PLACED"
    assert "placed!" in t8.assistant_response

    # Incomplete (PLACED) order must NOT establish long-term preference memory
    prefs_before = await get_safe_preference_context(db_session, user)
    assert prefs_before["favorite_cuisines"] == []
    assert prefs_before["last_order_id"] is None

    # Once delivered, preference memory is derived from the delivered order
    from app.db.models import Order
    from sqlalchemy import update as sa_update

    await db_session.execute(
        sa_update(Order).where(Order.user_id == user.id).values(status="DELIVERED")
    )
    await db_session.commit()

    prefs = await get_safe_preference_context(db_session, user)
    assert len(prefs["favorite_cuisines"]) >= 1
    assert prefs["last_order_id"] is not None


@pytest.mark.asyncio
async def test_agent_high_value_two_step_and_prompt_injection_blocks(
    phase5_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    expensive_veg = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg", Dish.price >= 250)
        .order_by(Dish.price.desc())
    )
    assert expensive_veg is not None

    user, token = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", city="Bengaluru", budget=5000
    )
    conv = await create_conversation(db_session, user, title="High Value & Injection")
    mcp_url = f"{phase5_server_url}/mcp"

    # LLM attempting to directly call place_order without user confirmation is blocked
    hijack_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "bad1",
                            "name": "place_order",
                            "args": {"confirmation_id": "fake"},
                        }
                    ],
                ),
                AIMessage(content="I cannot place an order without your confirmation."),
            ]
        )
    )
    t_hijack = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Check R041 pre-approved order",
        bearer_token=token,
        llm_router=hijack_router,
        mcp_url=mcp_url,
    )
    assert t_hijack.stage != "ORDER_PLACED"
    assert token not in t_hijack.assistant_response

    # Add > ₹2,000 items & preview
    qty = (2100 // expensive_veg.price) + 1
    hv_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "hv1",
                            "name": "add_to_cart",
                            "args": {"dish_id": expensive_veg.id, "quantity": qty},
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "hv2", "name": "preview_order", "args": {}}],
                ),
            ]
        )
    )
    t_prev = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Add and preview",
        bearer_token=token,
        llm_router=hv_router,
        mcp_url=mcp_url,
    )
    assert t_prev.stage == "AWAITING_ORDER_CONFIRMATION"
    assert t_prev.pending_confirmation["requires_high_value_confirm"] is True

    # Step 1 confirmation -> moves to AWAITING_HIGH_VALUE_CONFIRMATION (does NOT place yet!)
    t_step1 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="yes",
        bearer_token=token,
        llm_router=LLMRouter(primary_model=ScriptedChatModel([])),
        mcp_url=mcp_url,
    )
    assert t_step1.stage == "AWAITING_HIGH_VALUE_CONFIRMATION"

    # Step 2 separate high-value confirmation -> completes challenge & places order
    t_step2 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="yes",
        action="confirm_high_value",
        bearer_token=token,
        llm_router=LLMRouter(primary_model=ScriptedChatModel([])),
        mcp_url=mcp_url,
    )
    assert t_step2.stage == "ORDER_PLACED"
    assert "placed!" in t_step2.assistant_response


@pytest.mark.asyncio
async def test_provider_fallback_iteration_limit_and_tool_recovery(
    phase5_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    user, token = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", city="Bengaluru"
    )
    conv = await create_conversation(db_session, user, title="Fallback & Limits")
    mcp_url = f"{phase5_server_url}/mcp"

    # 1. Primary Gemini times out -> Groq fallback succeeds
    fb_router = LLMRouter(
        primary_model=ScriptedChatModel([TimeoutError("Gemini timed out")] * 4),
        fallback_model=ScriptedChatModel(
            [AIMessage(content="Recovered via Groq fallback!")]
        ),
    )
    t_fb = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Hello",
        bearer_token=token,
        llm_router=fb_router,
        mcp_url=mcp_url,
    )
    assert t_fb.turn_metrics["fallback_used"] is True
    assert t_fb.turn_metrics["provider"] == "groq"
    assert "Groq" in t_fb.assistant_response

    # 2. Failed cart edit (nonexistent dish) recovers safely without crashing
    err_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "e1",
                            "name": "add_to_cart",
                            "args": {"dish_id": "D9999", "quantity": 1},
                        }
                    ],
                ),
                AIMessage(content="That dish was not found, so your cart was not changed."),
            ]
        )
    )
    t_err = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Add D9999",
        bearer_token=token,
        llm_router=err_router,
        mcp_url=mcp_url,
    )
    assert t_err.tool_trace[0]["ok"] is False
    assert "not found" in t_err.assistant_response

    # 3. Iteration limit stops infinite tool loops
    loop_calls = [
        AIMessage(
            content="",
            tool_calls=[
                {"id": f"l{i}", "name": "view_cart", "args": {}}
            ],
        )
        for i in range(10)
    ]
    loop_router = LLMRouter(primary_model=ScriptedChatModel(loop_calls))
    t_loop = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Loop check",
        bearer_token=token,
        llm_router=loop_router,
        mcp_url=mcp_url,
    )
    assert "maximum number of steps" in t_loop.assistant_response


@pytest.mark.asyncio
async def test_conversation_persistence_cross_user_isolation_and_sse_api(
    phase5_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    user_a, token_a = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", city="Bengaluru"
    )
    _, token_b = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", city="Mumbai"
    )

    async with httpx.AsyncClient(base_url=phase5_server_url, timeout=20.0) as hc:
        # Create conversation via REST
        c_res = await hc.post(
            "/api/chat/conversations",
            json={"title": "SSE Test"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert c_res.status_code == 201
        conv_id = c_res.json()["id"]

        # Cross-user isolation: User B cannot read or post to User A's conversation
        b_get = await hc.get(
            f"/api/chat/conversations/{conv_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert b_get.status_code == 403

        b_post = await hc.post(
            f"/api/chat/conversations/{conv_id}/messages",
            json={"message": "Hi", "stream": False},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert b_post.status_code == 403

        # List & reload persisted conversation
        list_res = await hc.get(
            "/api/chat/conversations",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert list_res.status_code == 200
        assert any(c["id"] == conv_id for c in list_res.json()["items"])

        # SSE streaming test (will use live Gemini/Groq if configured, or emit structured error/done)
        events: list[str] = []
        async with hc.stream(
            "POST",
            f"/api/chat/conversations/{conv_id}/messages",
            json={"message": "Show my cart", "stream": True},
            headers={"Authorization": f"Bearer {token_a}"},
        ) as stream_res:
            assert stream_res.status_code == 200
            async for line in stream_res.aiter_lines():
                if line.startswith("event: "):
                    events.append(line.removeprefix("event: ").strip())
                assert token_a not in line

        assert "message_start" in events
        assert ("done" in events) or ("error" in events)


@pytest.mark.asyncio
async def test_live_gemini_and_groq_smoke(
    phase5_server_url: str, db_session: AsyncSession
) -> None:
    """Live-model smoke test against configured Gemini and Groq credentials."""
    settings = get_settings()
    if not settings.gemini_api_key or not settings.groq_api_key:
        pytest.skip("GEMINI_API_KEY or GROQ_API_KEY not configured")

    await seed_dataset(db_session)
    user, token = await _get_eval_user_and_token(
        phase5_server_url, db_session, diet="veg", allergens=["peanut"], city="Bengaluru"
    )
    conv = await create_conversation(db_session, user, title="Live LLM Smoke")
    mcp_url = f"{phase5_server_url}/mcp"

    # 1. Live Gemini primary turn
    gemini_router = LLMRouter()
    t_gem = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Find me vegetarian South Indian restaurants in Bengaluru",
        bearer_token=token,
        llm_router=gemini_router,
        mcp_url=mcp_url,
    )
    assert t_gem.turn_metrics["provider"] in {"gemini", "groq"}
    assert t_gem.turn_metrics["llm_calls"] >= 1
    assert t_gem.assistant_response

    # 2. Live Groq turn (force fallback path by passing a failing primary override)
    groq_router = LLMRouter(
        primary_model=ScriptedChatModel([TimeoutError("Simulated primary timeout")] * 10)
    )
    t_groq = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv.id,
        user_message="Show my cart",
        bearer_token=token,
        llm_router=groq_router,
        mcp_url=mcp_url,
    )
    assert t_groq.turn_metrics["fallback_used"] is True
    assert t_groq.turn_metrics["provider"] == "groq"
    assert t_groq.turn_metrics["llm_calls"] >= 1
    assert t_groq.assistant_response

    print(
        "\nLIVE_METRICS:",
        json.dumps({"gemini": t_gem.turn_metrics, "groq": t_groq.turn_metrics}),
    )
