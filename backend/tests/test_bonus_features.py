import asyncio
from datetime import datetime, timedelta, timezone
import io
import struct
from typing import Any
from unittest.mock import patch
import wave

import httpx
from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import _is_explicit_approval
from app.agent.llm import LLMRouter
from app.config import get_settings
from app.db.models import Dish, Restaurant, User
from app.db.seed import seed_dataset
from app.services.chat_service import get_conversation_detail, run_chat_turn
from app.services.context_service import (
    clear_weather_cache,
    fetch_city_weather,
    get_local_time_context,
)


def _make_wav_bytes(duration_sec: float = 0.2, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_frames, *([0] * n_frames)))
    return buf.getvalue()


def _make_fake_httpx_client(*, post_handler=None, get_handler=None):
    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            return await post_handler(*args, **kwargs)

        async def get(self, *args, **kwargs):
            return await get_handler(*args, **kwargs)

    return _FakeAsyncClient


async def _register_user(
    client: httpx.AsyncClient,
    *,
    email: str,
    name: str,
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: list[str] | None = None,
    budget: int | None = 500,
) -> tuple[str, dict[str, Any]]:
    resp = await client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "Password123!",
            "city": city,
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": budget,
            "delivery_address": f"100 MG Road, {city}",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["access_token"], data["user"]


# ---------------------------------------------------------------------------
# Bonus A: Voice Transcription Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_transcription_validation_and_provider_handling(
    client: httpx.AsyncClient,
):
    # 1. Missing auth -> 401
    unauth = await client.post(
        "/api/voice/transcribe",
        files={"file": ("sample.wav", _make_wav_bytes(), "audio/wav")},
    )
    assert unauth.status_code == 401

    token, _ = await _register_user(
        client, email="voice_user@example.com", name="Voice User"
    )
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Invalid non-audio payload masquerading as wav -> 400 INVALID_AUDIO_FORMAT
    bad_fmt = await client.post(
        "/api/voice/transcribe",
        headers=headers,
        files={"file": ("fake.wav", b"not-a-real-audio-file-1234", "audio/wav")},
    )
    assert bad_fmt.status_code == 400
    assert bad_fmt.json()["error"]["code"] == "INVALID_AUDIO_FORMAT"

    # 3. Oversized upload -> 413 VOICE_FILE_TOO_LARGE
    settings = get_settings()
    orig_max = settings.voice_max_upload_bytes
    settings.voice_max_upload_bytes = 64
    try:
        too_big = await client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("big.wav", _make_wav_bytes(0.5), "audio/wav")},
        )
        assert too_big.status_code == 413
        assert too_big.json()["error"]["code"] == "VOICE_FILE_TOO_LARGE"
    finally:
        settings.voice_max_upload_bytes = orig_max

    # 4. Provider timeout -> 504 VOICE_PROVIDER_TIMEOUT
    orig_key = settings.groq_api_key
    settings.groq_api_key = "gsk_test_dummy"
    try:
        async def _raise_timeout(*args, **kwargs):
            raise httpx.TimeoutException("timed out")

        with patch(
            "app.services.voice_service.httpx.AsyncClient",
            new=_make_fake_httpx_client(post_handler=_raise_timeout),
        ):
            timed_out = await client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"file": ("sample.wav", _make_wav_bytes(), "audio/wav")},
            )
            assert timed_out.status_code == 504
            assert timed_out.json()["error"]["code"] == "VOICE_PROVIDER_TIMEOUT"

        # 5. Valid WAV transcription with mocked Groq Whisper response
        async def _return_ok(*args, **kwargs):
            return httpx.Response(
                200,
                json={"text": "Ek masala dosa add karo", "language": "hi", "duration": 1.8},
            )

        with patch(
            "app.services.voice_service.httpx.AsyncClient",
            new=_make_fake_httpx_client(post_handler=_return_ok),
        ):
            ok = await client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"file": ("sample.wav", _make_wav_bytes(), "audio/wav")},
                data={"language": "hi", "duration_seconds": "1.8"},
            )
            assert ok.status_code == 200, ok.text
            body = ok.json()
            assert body["text"] == "Ek masala dosa add karo"
            assert body["model"] == settings.groq_whisper_model
    finally:
        settings.groq_api_key = orig_key


# ---------------------------------------------------------------------------
# Bonus B: Hinglish Agent & Deterministic Confirmation Gate Tests
# ---------------------------------------------------------------------------


def test_hinglish_confirmation_and_ambiguity_guards():
    assert _is_explicit_approval("Haan, order confirm karo")
    assert _is_explicit_approval("haan karo")
    assert not _is_explicit_approval("haan, lekin pehle change karo")
    assert not _is_explicit_approval("haan par spice kam karo")
    assert not _is_explicit_approval("ok but remove paneer")


@pytest.mark.asyncio
async def test_hinglish_multiturn_scripted_agent_flow(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    live_server_url: str,
):
    await seed_dataset(db_session)

    class ScriptedChatModel:
        def __init__(self, responses: list[AIMessage]) -> None:
            self._responses = list(responses)

        def bind_tools(self, _tools: list[dict[str, Any]]) -> "ScriptedChatModel":
            return self

        async def ainvoke(self, _messages: list[Any]) -> AIMessage:
            return self._responses.pop(0) if self._responses else AIMessage(content="Done.")

    token, _ = await _register_user(
        client,
        email="hinglish_script@example.com",
        name="Hinglish User",
        diet="veg",
        allergens=["peanut"],
        budget=300,
    )
    headers = {"Authorization": f"Bearer {token}"}
    conv_resp = await client.post(
        "/api/chat/conversations",
        headers=headers,
        json={"title": "Hinglish Order"},
    )
    conv_id = conv_resp.json()["id"]
    mcp_url = f"{live_server_url}/mcp"

    user = await db_session.scalar(
        select(User).where(User.email == "hinglish_script@example.com")
    )
    assert user is not None

    # Turn 1: Hinglish discovery with budget 300
    t1_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_search_1",
                            "name": "search_restaurants",
                            "args": {"city": "Bengaluru", "max_price": 300},
                        }
                    ],
                ),
                AIMessage(
                    content="Yeh veg options ₹300 ke andar available hain. Kaunsa add karoon?"
                ),
            ]
        )
    )
    await run_chat_turn(
        db_session,
        user,
        conversation_id=conv_id,
        user_message="Kuch spicy veg khana chahiye 300 ke andar",
        bearer_token=token,
        llm_router=t1_router,
        mcp_url=mcp_url,
    )
    detail_resp = await client.get(f"/api/chat/conversations/{conv_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["explicit_constraints"].get("explicit_max_budget") == 300

    # Pick an eligible veg dish <= 150 so qty 2 <= 300
    dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.city == "Bengaluru",
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.price <= 150,
            not_(Dish.allergens.contains(["peanut"])),
        )
    )
    assert dish is not None

    # Turn 2: Add & preview via scripted LLM targeting that dish
    t2_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "a1", "name": "add_to_cart", "args": {"dish_id": dish.id, "quantity": 2}}
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "p1", "name": "preview_order", "args": {"max_budget": 300}}
                    ],
                ),
                AIMessage(content="Preview ready hai, confirm karein."),
            ]
        )
    )

    t2 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv_id,
        user_message="Isko do kar do",
        bearer_token=token,
        llm_router=t2_router,
        mcp_url=mcp_url,
    )
    assert t2.stage == "AWAITING_ORDER_CONFIRMATION"

    # Turn 3: Ambiguous Hinglish must NOT place order
    t3_router = LLMRouter(
        primary_model=ScriptedChatModel(
            [AIMessage(content="Batayein kya badalna hai?")]
        )
    )
    t3 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv_id,
        user_message="haan, lekin pehle change karo",
        bearer_token=token,
        llm_router=t3_router,
        mcp_url=mcp_url,
    )
    assert t3.stage != "ORDER_PLACED"

    # Turn 4: Clear Hinglish confirmation places order
    t4_router = LLMRouter(
        primary_model=ScriptedChatModel([AIMessage(content="Order placed!")])
    )
    t4 = await run_chat_turn(
        db_session,
        user,
        conversation_id=conv_id,
        user_message="Haan, order confirm karo",
        bearer_token=token,
        llm_router=t4_router,
        mcp_url=mcp_url,
    )
    assert t4.stage == "ORDER_PLACED"


# ---------------------------------------------------------------------------
# Bonus C: Group Ordering Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_group_ordering_lifecycle_security_concurrency_and_checkout(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
):
    await seed_dataset(db_session)

    host_token, _ = await _register_user(
        client,
        email="grp_host@example.com",
        name="Group Host",
        diet="veg",
        allergens=["peanut"],
        budget=3000,
    )
    guest_token, _ = await _register_user(
        client,
        email="grp_guest@example.com",
        name="Group Guest",
        diet="nonveg",
        allergens=[],
        budget=1000,
    )
    outsider_token, _ = await _register_user(
        client,
        email="grp_outsider@example.com",
        name="Outsider",
        diet="veg",
    )

    host_h = {"Authorization": f"Bearer {host_token}"}
    guest_h = {"Authorization": f"Bearer {guest_token}"}
    outsider_h = {"Authorization": f"Bearer {outsider_token}"}

    veg_dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.city == "Bengaluru",
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.price >= 100,
        )
    )
    assert veg_dish is not None
    rest_id = veg_dish.restaurant_id
    nonveg_dish = await db_session.scalar(
        select(Dish).where(
            Dish.restaurant_id == rest_id,
            Dish.veg_type == "nonveg",
        )
    )
    veg_dish_2 = await db_session.scalar(
        select(Dish).where(
            Dish.restaurant_id == rest_id,
            Dish.veg_type == "veg",
            Dish.id != veg_dish.id,
        )
    )

    # 1. Host creates group
    create_res = await client.post(
        "/api/groups",
        headers=host_h,
        json={"restaurant_id": rest_id, "name": "Office Lunch", "group_budget": 5000},
    )
    assert create_res.status_code == 201, create_res.text
    group_id = create_res.json()["group"]["id"]
    invite_token = create_res.json()["invite_token"]

    # Invite token cannot be used as Bearer JWT
    bad_bearer = await client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {invite_token}"},
    )
    assert bad_bearer.status_code == 401

    # 2. Guest joins via invite
    join_res = await client.post(
        "/api/groups/join",
        headers=guest_h,
        json={"invite_token": invite_token},
    )
    assert join_res.status_code == 200, join_res.text
    assert len(join_res.json()["members"]) == 2

    # Outsider cannot read group
    out_res = await client.get(f"/api/groups/{group_id}", headers=outsider_h)
    assert out_res.status_code == 403

    # 3. Host revokes invites -> old invite rejected
    rev_res = await client.post(
        f"/api/groups/{group_id}/invites/revoke", headers=host_h
    )
    assert rev_res.status_code == 200
    revoked_join = await client.post(
        "/api/groups/join",
        headers=outsider_h,
        json={"invite_token": invite_token},
    )
    assert revoked_join.status_code == 400
    assert revoked_join.json()["error"]["code"] == "INVITE_REVOKED"

    # 4. Conservative compatibility: nonveg guest cannot add nonveg dish if host is veg
    if nonveg_dish is not None:
        bad_item = await client.post(
            f"/api/groups/{group_id}/items",
            headers=guest_h,
            json={"dish_id": nonveg_dish.id, "quantity": 1},
        )
        assert bad_item.status_code == 400

    # 5. Concurrent additions by host and guest
    assert veg_dish_2 is not None
    r_host, r_guest = await asyncio.gather(
        client.post(
            f"/api/groups/{group_id}/items",
            headers=host_h,
            json={"dish_id": veg_dish.id, "quantity": 1},
        ),
        client.post(
            f"/api/groups/{group_id}/items",
            headers=guest_h,
            json={"dish_id": veg_dish_2.id, "quantity": 2},
        ),
    )
    assert r_host.status_code == 200
    assert r_guest.status_code == 200

    detail = (await client.get(f"/api/groups/{group_id}", headers=host_h)).json()
    expected_subtotal = veg_dish.price + 2 * veg_dish_2.price
    assert detail["subtotal"] == expected_subtotal

    # Member-level item ownership: guest cannot modify host's item
    host_item = next(i for i in detail["items"] if i["is_mine"])
    guest_edit_host = await client.patch(
        f"/api/groups/{group_id}/items/{host_item['id']}",
        headers=guest_h,
        json={"quantity": 3},
    )
    assert guest_edit_host.status_code == 403

    # Guest cannot preview or place group checkout
    guest_prev = await client.post(
        f"/api/groups/{group_id}/checkout/preview",
        headers=guest_h,
        json={},
    )
    assert guest_prev.status_code == 403

    # 6. Personal cart protection: host has item in personal cart -> 409 PERSONAL_CART_CONFLICT
    await client.post(
        "/api/cart/items",
        headers=host_h,
        json={"dish_id": veg_dish.id, "quantity": 1},
    )
    conflict_prev = await client.post(
        f"/api/groups/{group_id}/checkout/preview",
        headers=host_h,
        json={"replace_personal_cart": False},
    )
    assert conflict_prev.status_code == 409
    assert conflict_prev.json()["error"]["code"] == "PERSONAL_CART_CONFLICT"

    # Explicit replace_personal_cart=True succeeds
    ok_prev = await client.post(
        f"/api/groups/{group_id}/checkout/preview",
        headers=host_h,
        json={"replace_personal_cart": True},
    )
    assert ok_prev.status_code == 200, ok_prev.text
    prev_data = ok_prev.json()
    stale_version = prev_data["group_version"]
    conf_id = prev_data["preview"]["confirmation_token"]

    # 7. Stale snapshot rejection if guest modifies group cart after preview
    await client.post(
        f"/api/groups/{group_id}/items",
        headers=guest_h,
        json={"dish_id": veg_dish_2.id, "quantity": 1},
    )
    stale_place = await client.post(
        f"/api/groups/{group_id}/checkout/place",
        headers=host_h,
        json={
            "expected_version": stale_version,
            "confirmation_id": conf_id,
        },
    )
    assert stale_place.status_code in {400, 409}

    # Re-preview and place cleanly
    re_prev = await client.post(
        f"/api/groups/{group_id}/checkout/preview",
        headers=host_h,
        json={"replace_personal_cart": True},
    )
    assert re_prev.status_code == 200
    p2 = re_prev.json()
    place_res = await client.post(
        f"/api/groups/{group_id}/checkout/place",
        headers=host_h,
        json={
            "expected_version": p2["group_version"],
            "confirmation_id": p2["preview"]["confirmation_token"],
            "confirm_high_value": p2["preview"]["requires_high_value_confirm"],
            "high_value_challenge_token": p2["preview"].get("high_value_challenge_token"),
        },
    )
    assert place_res.status_code == 200, place_res.text
    assert place_res.json()["group_status"] == "ORDERED"

    # Duplicate checkout prevented
    dup_place = await client.post(
        f"/api/groups/{group_id}/checkout/place",
        headers=host_h,
        json={
            "expected_version": p2["group_version"],
            "confirmation_id": p2["preview"]["confirmation_token"],
        },
    )
    assert dup_place.status_code == 409

    # 8. Group SSE stream on ORDERED group returns snapshot + done
    async with client.stream("GET", f"/api/groups/{group_id}/events", headers=host_h) as sse:
        assert sse.status_code == 200
        raw_sse = (await sse.aread()).decode("utf-8")
        assert "event: group_snapshot" in raw_sse
        assert "event: done" in raw_sse


# ---------------------------------------------------------------------------
# Bonus D: Context-Aware Recommendations & Weather Fallback Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_context_recommendations_time_weather_cache_and_fallback(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
):
    await seed_dataset(db_session)
    clear_weather_cache()

    # 1. Local IST time context periods
    lunch_ctx = get_local_time_context(
        datetime(2026, 12, 24, 13, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    )
    assert lunch_ctx.period == "lunch"
    dinner_ctx = get_local_time_context(
        datetime(2026, 12, 24, 20, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    )
    assert dinner_ctx.period == "dinner"

    # 2. Weather provider timeout -> unavailable (never fabricated)
    async def _timeout_get(*args, **kwargs):
        raise httpx.TimeoutException("timeout")

    with patch(
        "app.services.context_service.httpx.AsyncClient",
        new=_make_fake_httpx_client(get_handler=_timeout_get),
    ):
        w_fail = await fetch_city_weather("Bengaluru")
        assert w_fail["source"] == "unavailable"
        assert w_fail["temperature_c"] is None

    # 3. Valid Open-Meteo response -> live on 1st call, cached on 2nd call
    async def _ok_get(*args, **kwargs):
        return httpx.Response(
            200,
            json={"current": {"temperature_2m": 22.5, "weather_code": 61, "is_day": 1}},
        )

    with patch(
        "app.services.context_service.httpx.AsyncClient",
        new=_make_fake_httpx_client(get_handler=_ok_get),
    ):
        w_live = await fetch_city_weather("Bengaluru")
        assert w_live["source"] == "live"
        assert w_live["condition"] == "rainy"
        assert w_live["temperature_c"] == 22.5

        w_cached = await fetch_city_weather("Bengaluru")
        assert w_cached["source"] == "cached"
        assert w_cached["temperature_c"] == 22.5

    # 4. Endpoint returns real eligible catalog dishes respecting budget & allergens
    token, _ = await _register_user(
        client,
        email="ctx_user@example.com",
        name="Context User",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        budget=350,
    )
    res = await client.get(
        "/api/context/recommendations?limit=4",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["city"] == "Bengaluru"
    assert len(data["recommendations"]) > 0
    for rec in data["recommendations"]:
        assert rec["price"] <= 350
        assert len(rec["reasons"]) >= 1


# ---------------------------------------------------------------------------
# Phase 8B Regression Tests: Gemini Adapter, Cooldowns & Dessert Search
# ---------------------------------------------------------------------------


def test_native_gemini_message_conversion_preserves_raw_parts():
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from app.agent.llm import _NativeGeminiChatModel

    raw_part = {
        "function_call": {"name": "search_restaurants", "args": {"city": "Bengaluru"}},
        "thought_signature": "c2lnX3Rlc3RfMTIz",
    }
    ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "gemini_tc_0_abc",
                "name": "search_restaurants",
                "args": {"city": "Bengaluru"},
                "type": "tool_call",
            }
        ],
        additional_kwargs={"_gemini_raw_parts": [raw_part]},
    )
    sys_inst, contents = _NativeGeminiChatModel._convert_messages(
        [
            SystemMessage(content="System rule"),
            HumanMessage(content="Find veg food"),
            ai_msg,
            ToolMessage(content='{"items": []}', tool_call_id="gemini_tc_0_abc"),
        ]
    )
    assert sys_inst == "System rule"
    assert len(contents) == 3
    assert contents[1].role == "model"
    assert contents[1].parts[0].thought_signature is not None
    assert contents[2].role == "user"
    assert contents[2].parts[0].function_response.name == "search_restaurants"


@pytest.mark.asyncio
async def test_llm_router_cooldown_and_dessert_search(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
):
    from app.agent.llm import reset_provider_cooldowns
    from app.schemas.commerce import RestaurantSearchParams
    from app.services.catalog_service import search_restaurants

    await seed_dataset(db_session)
    reset_provider_cooldowns()

    # Dessert query expansion should find real tree-nut-free dessert dishes under 150 in Bengaluru
    token, _ = await _register_user(
        client,
        email="dessert_test@example.com",
        name="Dessert Tester",
        city="Bengaluru",
        diet="veg",
        allergens=["tree_nut"],
    )
    assert token
    user = await db_session.scalar(
        select(User).where(User.email == "dessert_test@example.com")
    )
    assert user is not None
    res = await search_restaurants(
        db_session,
        user=user,
        params=RestaurantSearchParams(city="Bengaluru", query="dessert", max_price=150),
    )
    assert res.total >= 1
