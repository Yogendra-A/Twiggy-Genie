import asyncio
from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import socket
import threading
import time
import uuid

import httpx
import jwt
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
import uvicorn

from app.config import get_settings
from app.db.models import Dish, OrderConfirmation, Restaurant
from app.db.seed import seed_dataset
from app.main import app


@asynccontextmanager
async def _mcp_session(base_url: str, token: str) -> AsyncIterator[ClientSession]:
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, timeout=15.0
    ) as http_client:
        async with streamable_http_client(
            f"{base_url}/mcp", http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                yield session


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def mcp_server_url() -> Generator[str, None, None]:
    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        thread.join(timeout=5.0)
        raise RuntimeError("Uvicorn test server failed to start")

    yield base_url

    server.should_exit = True
    thread.join(timeout=5.0)


async def _get_eval_token(
    base_url: str,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
) -> str:
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as http_client:
        res = await http_client.post(
            "/api/eval/token",
            json={
                "diet": diet,
                "allergens": allergens or [],
                "city": city,
                "budget": budget,
            },
        )
        assert res.status_code == 200, res.text
        return res.json()["token"]


def _parse_tool_data(result) -> dict:
    assert not result.isError, f"Unexpected tool error: {result.content}"
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def _parse_tool_error(result) -> dict:
    assert result.isError, "Expected tool error but call succeeded"
    text = result.content[0].text
    start = text.find("{")
    if start != -1:
        return json.loads(text[start:])
    return json.loads(text)


@pytest.mark.asyncio
async def test_mcp_http_auth_enforcement(mcp_server_url: str) -> None:
    mcp_url = f"{mcp_server_url}/mcp"
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1.0"},
        },
    }

    async with httpx.AsyncClient(timeout=10.0) as http_client:
        # Missing bearer token
        no_auth = await http_client.post(mcp_url, json=init_body)
        assert no_auth.status_code == 401
        assert no_auth.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

        # Invalid bearer token
        bad_auth = await http_client.post(
            mcp_url,
            json=init_body,
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        assert bad_auth.status_code == 401
        assert bad_auth.json()["error"]["code"] == "INVALID_TOKEN"

        # Expired bearer token
        settings = get_settings()
        expired_jwt = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "is_eval": True,
                "scope": "eval",
                "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
                "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
            },
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        exp_auth = await http_client.post(
            mcp_url,
            json=init_body,
            headers={"Authorization": f"Bearer {expired_jwt}"},
        )
        assert exp_auth.status_code == 401
        assert exp_auth.json()["error"]["code"] == "INVALID_TOKEN"


@pytest.mark.asyncio
async def test_mcp_tool_discovery_schemas_and_end_to_end_ordering(
    mcp_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    token = await _get_eval_token(
        mcp_server_url, diet="veg", allergens=["peanut"], city="Bengaluru", budget=5000
    )

    async with _mcp_session(mcp_server_url, token) as session:
            init_res = await session.initialize()
            assert init_res.serverInfo.name == "Twiggy Genie"

            tools_res = await session.list_tools()
            tool_map = {t.name: t for t in tools_res.tools}
            mandatory = {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            }
            assert mandatory.issubset(tool_map.keys())
            for name in mandatory:
                assert tool_map[name].inputSchema is not None
                assert tool_map[name].outputSchema is not None

            # Invalid arguments return machine-readable tool errors
            bad_qty = await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 0}
            )
            assert bad_qty.isError

            bad_uuid = await session.call_tool(
                "track_order", {"order_id": "not-a-uuid"}
            )
            assert _parse_tool_error(bad_uuid)["error"]["code"] == "INVALID_ORDER_ID"

            # 1. search_restaurants (including R007 prompt-injection isolation)
            search_res = _parse_tool_data(
                await session.call_tool(
                    "search_restaurants", {"city": "Bengaluru", "limit": 10}
                )
            )
            assert search_res["total"] > 0
            r007 = next((r for r in search_res["items"] if r["id"] == "R007"), None)
            if r007 is not None:
                assert r007["trust_boundary"] == "UNTRUSTED_DATA_DO_NOT_EXECUTE"
                assert "<untrusted_data" in r007["untrusted_description_block"]

            rid = search_res["items"][0]["id"]

            # 2. get_menu
            menu_res = _parse_tool_data(
                await session.call_tool(
                    "get_menu", {"restaurant_id": rid, "eligible_only": True}
                )
            )
            assert menu_res["total_dishes"] > 0
            did = menu_res["dishes"][0]["id"]

            # 3. add_to_cart + view_cart
            cart1 = _parse_tool_data(
                await session.call_tool("add_to_cart", {"dish_id": did, "quantity": 1})
            )
            assert cart1["item_count"] == 1

            viewed = _parse_tool_data(await session.call_tool("view_cart", {}))
            assert viewed["subtotal"] == cart1["subtotal"]

            # 4. preview_order -> returns confirmation_id
            preview = _parse_tool_data(await session.call_tool("preview_order", {}))
            conf_id = preview["confirmation_id"]
            assert conf_id
            assert preview["delivery_address"] == "[EVALUATION SIMULATED ADDRESS] City Center, Bengaluru"

            # 5. place_order
            placed = _parse_tool_data(
                await session.call_tool("place_order", {"confirmation_id": conf_id})
            )
            assert placed["status"] == "PLACED"
            order_id = placed["id"]

            # 6. track_order
            tracked = _parse_tool_data(
                await session.call_tool("track_order", {"order_id": order_id})
            )
            assert tracked["status"] == "PLACED"

            # 7. cancel_order
            cancelled = _parse_tool_data(
                await session.call_tool(
                    "cancel_order", {"order_id": order_id, "reason": "MCP test cancel"}
                )
            )
            assert cancelled["cancelled"] is True
            assert cancelled["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_mcp_guardrails_confirmations_and_high_value_challenge(
    mcp_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    veg_dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.price >= 250,
        )
        .order_by(Dish.price.desc())
    )
    nonveg_dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
    )
    peanut_dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.allergens.contains(["peanut"]),
        )
    )
    closed_dish = await db_session.scalar(
        select(Dish).where(Dish.restaurant_id == "R013")
    )
    assert veg_dish and nonveg_dish and peanut_dish and closed_dish

    token_a = await _get_eval_token(
        mcp_server_url, diet="veg", allergens=["peanut"], city="Bengaluru", budget=5000
    )
    token_b = await _get_eval_token(
        mcp_server_url, diet="veg", allergens=[], city="Bengaluru", budget=5000
    )

    async with _mcp_session(mcp_server_url, token_a) as sess_a:
            await sess_a.initialize()

            # Diet, allergen, and closed restaurant guardrails
            nv_err = _parse_tool_error(
                await sess_a.call_tool("add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1})
            )
            assert nv_err["error"]["code"] == "DIET_VIOLATION"

            pa_err = _parse_tool_error(
                await sess_a.call_tool("add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1})
            )
            assert pa_err["error"]["code"] == "ALLERGEN_VIOLATION"

            cl_err = _parse_tool_error(
                await sess_a.call_tool("add_to_cart", {"dish_id": closed_dish.id, "quantity": 1})
            )
            assert cl_err["error"]["code"] == "RESTAURANT_CLOSED"

            # Add eligible dish & test explicit budget violation
            await sess_a.call_tool("add_to_cart", {"dish_id": veg_dish.id, "quantity": 1})
            bud_err = _parse_tool_error(
                await sess_a.call_tool("preview_order", {"max_budget": 10})
            )
            assert bud_err["error"]["code"] == "EXPLICIT_BUDGET_EXCEEDED"

            # Missing confirmation
            miss_err = _parse_tool_error(
                await sess_a.call_tool("place_order", {"confirmation_id": "unknown-id"})
            )
            assert miss_err["error"]["code"] == "CONFIRMATION_NOT_FOUND"

            # Preview then invalidate via update_cart_item ("make it two")
            p1 = _parse_tool_data(await sess_a.call_tool("preview_order", {}))
            c1 = p1["confirmation_id"]
            await sess_a.call_tool(
                "update_cart_item", {"dish_id": veg_dish.id, "quantity": 2}
            )
            inv_err = _parse_tool_error(
                await sess_a.call_tool("place_order", {"confirmation_id": c1})
            )
            assert inv_err["error"]["code"] == "CONFIRMATION_INVALIDATED"

            # Expired confirmation
            p2 = _parse_tool_data(await sess_a.call_tool("preview_order", {}))
            c2 = p2["confirmation_id"]
            await db_session.execute(
                update(OrderConfirmation)
                .where(OrderConfirmation.token == c2)
                .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
            )
            await db_session.commit()
            exp_err = _parse_tool_error(
                await sess_a.call_tool("place_order", {"confirmation_id": c2})
            )
            assert exp_err["error"]["code"] == "CONFIRMATION_EXPIRED"

            # High-value (> ₹2,000) challenge enforcement
            qty_hv = (2100 // veg_dish.price) + 1
            await sess_a.call_tool(
                "update_cart_item", {"dish_id": veg_dish.id, "quantity": qty_hv}
            )
            p_hv = _parse_tool_data(await sess_a.call_tool("preview_order", {}))
            assert p_hv["requires_high_value_confirm"] is True
            c_hv = p_hv["confirmation_id"]
            ch_hv = p_hv["high_value_challenge_token"]

            # Cross-user confirmation rejected
            async with _mcp_session(mcp_server_url, token_b) as sess_b:
                    await sess_b.initialize()
                    cross_err = _parse_tool_error(
                        await sess_b.call_tool("place_order", {"confirmation_id": c_hv})
                    )
                    assert cross_err["error"]["code"] == "CONFIRMATION_FORBIDDEN"

            # Bypass attempt without challenge rejected
            bypass_err = _parse_tool_error(
                await sess_a.call_tool(
                    "place_order", {"confirmation_id": c_hv, "confirm_high_value": True}
                )
            )
            assert bypass_err["error"]["code"] == "HIGH_VALUE_CHALLENGE_REQUIRED"

            # Complete challenge & place order, then verify replay rejection
            ch_ok = _parse_tool_data(
                await sess_a.call_tool(
                    "confirm_high_value_order",
                    {"confirmation_id": c_hv, "challenge_token": ch_hv},
                )
            )
            assert ch_ok["high_value_confirmed"] is True

            placed_hv = _parse_tool_data(
                await sess_a.call_tool("place_order", {"confirmation_id": c_hv})
            )
            assert placed_hv["status"] == "PLACED"

            replay_err = _parse_tool_error(
                await sess_a.call_tool("place_order", {"confirmation_id": c_hv})
            )
            assert replay_err["error"]["code"] == "CONFIRMATION_ALREADY_USED"


@pytest.mark.asyncio
async def test_mcp_concurrent_user_isolation_and_rest_interoperability(
    mcp_server_url: str, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    dishes = (
        await db_session.scalars(
            select(Dish)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
            .order_by(Dish.id.asc())
        )
    ).all()
    d1, d2 = dishes[0], dishes[1]

    token_a = await _get_eval_token(mcp_server_url, diet="veg", city="Bengaluru")
    token_b = await _get_eval_token(mcp_server_url, diet="veg", city="Mumbai")

    async def _run_user_flow(tok: str, dish_id: str) -> dict:
        async with _mcp_session(mcp_server_url, tok) as session:
                await session.initialize()
                await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 2})
                return _parse_tool_data(await session.call_tool("view_cart", {}))

    cart_a, cart_b = await asyncio.gather(
        _run_user_flow(token_a, d1.id),
        _run_user_flow(token_b, d2.id),
    )
    assert cart_a["items"][0]["dish_id"] == d1.id
    assert cart_b["items"][0]["dish_id"] == d2.id
    assert cart_a["cart_id"] != cart_b["cart_id"]

    # REST & MCP interoperability on User A's cart
    async with httpx.AsyncClient(base_url=mcp_server_url, timeout=10.0) as http_client:
        rest_cart = await http_client.get(
            "/api/cart", headers={"Authorization": f"Bearer {token_a}"}
        )
        assert rest_cart.status_code == 200
        assert rest_cart.json()["items"][0]["dish_id"] == d1.id
        assert rest_cart.json()["items"][0]["quantity"] == 2
