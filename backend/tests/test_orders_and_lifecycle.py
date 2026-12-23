import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Dish, Order, OrderConfirmation, OrderStatusEvent, Restaurant
from app.db.seed import seed_dataset


async def _create_eval_headers(
    client: httpx.AsyncClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
) -> dict[str, str]:
    res = await client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.mark.asyncio
async def test_preview_place_reuse_expiry_cross_user_and_modified_cart(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.price <= 500,
        )
        .order_by(Dish.id.asc())
    )
    assert dish is not None

    headers_a = await _create_eval_headers(client, diet="veg", allergens=[])
    headers_b = await _create_eval_headers(client, diet="veg", allergens=[])

    # Add dish
    add_res = await client.post(
        "/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=headers_a
    )
    assert add_res.status_code == 201
    item_id = add_res.json()["items"][0]["id"]

    # Missing confirmation rejected
    missing_place = await client.post("/api/orders", json={}, headers=headers_a)
    assert missing_place.status_code == 422

    # Unknown confirmation rejected
    unknown_place = await client.post(
        "/api/orders",
        json={"confirmation_token": "nonexistent-token"},
        headers=headers_a,
    )
    assert unknown_place.status_code == 404

    # Preview
    preview1 = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "42 Indiranagar 100ft Rd, Bengaluru"},
        headers=headers_a,
    )
    assert preview1.status_code == 200, preview1.text
    token1 = preview1.json()["confirmation_token"]
    assert preview1.json()["total_amount"] == dish.price
    assert preview1.json()["requires_high_value_confirm"] is False

    # Cross-user confirmation rejected
    cross_place = await client.post(
        "/api/orders",
        json={"confirmation_token": token1},
        headers=headers_b,
    )
    assert cross_place.status_code == 403

    # Modifying cart invalidates token1
    await client.patch(
        f"/api/cart/items/{item_id}", json={"quantity": 2}, headers=headers_a
    )
    invalidated_place = await client.post(
        "/api/orders",
        json={"confirmation_token": token1},
        headers=headers_a,
    )
    assert invalidated_place.status_code == 409
    assert invalidated_place.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

    # Preview again and test expiry
    preview2 = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "42 Indiranagar 100ft Rd, Bengaluru"},
        headers=headers_a,
    )
    assert preview2.status_code == 200
    token2 = preview2.json()["confirmation_token"]

    await db_session.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.token == token2)
        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )
    await db_session.commit()

    expired_place = await client.post(
        "/api/orders",
        json={"confirmation_token": token2},
        headers=headers_a,
    )
    assert expired_place.status_code == 410
    assert expired_place.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    # Fresh preview and concurrent placement: only 1 succeeds, other gets 409
    preview3 = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "42 Indiranagar 100ft Rd, Bengaluru"},
        headers=headers_a,
    )
    assert preview3.status_code == 200
    token3 = preview3.json()["confirmation_token"]

    place_results = await asyncio.gather(
        client.post(
            "/api/orders", json={"confirmation_token": token3}, headers=headers_a
        ),
        client.post(
            "/api/orders", json={"confirmation_token": token3}, headers=headers_a
        ),
    )
    statuses = sorted(r.status_code for r in place_results)
    assert statuses == [201, 409]

    winner = next(r for r in place_results if r.status_code == 201).json()
    assert winner["status"] == "PLACED"
    assert winner["total_amount"] == dish.price * 2
    assert len(winner["items"]) == 1
    assert winner["items"][0]["dish_id"] == dish.id
    assert winner["items"][0]["quantity"] == 2
    assert winner["items"][0]["unit_price"] == dish.price

    # Cart cleared after placement
    cart_after = await client.get("/api/cart", headers=headers_a)
    assert cart_after.status_code == 200
    assert cart_after.json()["items"] == []

    # Reusing confirmation after placement fails
    reused = await client.post(
        "/api/orders", json={"confirmation_token": token3}, headers=headers_a
    )
    assert reused.status_code == 409
    assert reused.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"


@pytest.mark.asyncio
async def test_high_value_confirmation_and_profile_change_after_preview(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    expensive_dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.is_open.is_(True),
            Dish.veg_type == "nonveg",
            Dish.price >= 350,
        )
        .order_by(Dish.price.desc())
    )
    assert expensive_dish is not None

    headers = await _create_eval_headers(client, diet="nonveg", allergens=[])
    qty = (2100 // expensive_dish.price) + 1
    add_res = await client.post(
        "/api/cart/items",
        json={"dish_id": expensive_dish.id, "quantity": qty},
        headers=headers,
    )
    assert add_res.status_code == 201
    assert add_res.json()["subtotal"] > 2000

    preview = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "10 MG Road, Bengaluru"},
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["requires_high_value_confirm"] is True
    token = preview.json()["confirmation_token"]
    challenge_token = preview.json()["high_value_challenge_token"]
    assert challenge_token

    # Rejected without completing server challenge (even if confirm_high_value=True)
    rejected = await client.post(
        "/api/orders",
        json={"confirmation_token": token, "confirm_high_value": True},
        headers=headers,
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "HIGH_VALUE_CHALLENGE_REQUIRED"

    # Change user's diet to veg AFTER preview -> must be rejected on place_order
    patch_profile = await client.patch(
        "/api/profile", json={"diet": "veg"}, headers=headers
    )
    assert patch_profile.status_code == 200

    diet_changed_place = await client.post(
        "/api/orders",
        json={
            "confirmation_token": token,
            "confirm_high_value": True,
            "high_value_challenge_token": challenge_token,
        },
        headers=headers,
    )
    assert diet_changed_place.status_code == 422
    assert diet_changed_place.json()["error"]["code"] == "PROFILE_CHANGED_AFTER_PREVIEW"

    # Restore diet to nonveg, complete challenge, and place order
    await client.patch("/api/profile", json={"diet": "nonveg"}, headers=headers)
    placed = await client.post(
        "/api/orders",
        json={
            "confirmation_token": token,
            "confirm_high_value": True,
            "high_value_challenge_token": challenge_token,
        },
        headers=headers,
    )
    assert placed.status_code == 201
    assert placed.json()["total_amount"] == expensive_dish.price * qty


@pytest.mark.asyncio
async def test_order_lifecycle_progression_cancellation_and_authorization(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    dish = await db_session.scalar(
        select(Dish)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
        .order_by(Dish.id.asc())
    )
    assert dish is not None

    headers_a = await _create_eval_headers(client, diet="veg")
    headers_b = await _create_eval_headers(client, diet="veg")

    # Place Order 1 (to test progression)
    await client.post(
        "/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=headers_a
    )
    prev1 = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "101 Residency Rd, Bengaluru"},
        headers=headers_a,
    )
    order1 = (
        await client.post(
            "/api/orders",
            json={"confirmation_token": prev1.json()["confirmation_token"]},
            headers=headers_a,
        )
    ).json()
    order1_id = order1["id"]

    # Unauthorized tracking & cancellation by User B
    unauth_track = await client.get(f"/api/orders/{order1_id}", headers=headers_b)
    assert unauth_track.status_code == 403
    unauth_cancel = await client.post(
        f"/api/orders/{order1_id}/cancel", headers=headers_b
    )
    assert unauth_cancel.status_code == 403

    # Advance created_at to simulate elapsed time past DELIVERED
    settings = get_settings()
    await db_session.execute(
        update(Order)
        .where(Order.id == order1_id)
        .values(
            created_at=datetime.now(timezone.utc)
            - timedelta(seconds=settings.order_stage_delivered_seconds + 5)
        )
    )
    await db_session.commit()

    # Multiple tracking requests advance sequentially without duplicate transitions
    track1 = await client.get(f"/api/orders/{order1_id}", headers=headers_a)
    track2 = await client.get(f"/api/orders/{order1_id}", headers=headers_a)
    assert track1.status_code == 200
    assert track2.status_code == 200
    assert track1.json()["status"] == "DELIVERED"
    statuses = [e["status"] for e in track1.json()["status_events"]]
    assert statuses == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]
    event_count = await db_session.scalar(
        select(func.count())
        .select_from(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order1_id)
    )
    assert event_count == 5

    # Delivered order cannot be cancelled
    late_cancel = await client.post(
        f"/api/orders/{order1_id}/cancel", headers=headers_a
    )
    assert late_cancel.status_code == 409
    assert late_cancel.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

    # Place Order 2 and cancel while PLACED; cancelled order must not resume progression
    await client.post(
        "/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=headers_a
    )
    prev2 = await client.post(
        "/api/orders/preview",
        json={"delivery_address": "101 Residency Rd, Bengaluru"},
        headers=headers_a,
    )
    order2_id = (
        await client.post(
            "/api/orders",
            json={"confirmation_token": prev2.json()["confirmation_token"]},
            headers=headers_a,
        )
    ).json()["id"]

    cancelled = await client.post(
        f"/api/orders/{order2_id}/cancel",
        json={"reason": "Ordered by mistake"},
        headers=headers_a,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    await db_session.execute(
        update(Order)
        .where(Order.id == order2_id)
        .values(
            created_at=datetime.now(timezone.utc)
            - timedelta(seconds=settings.order_stage_delivered_seconds + 5)
        )
    )
    await db_session.commit()

    track_cancelled = await client.get(f"/api/orders/{order2_id}", headers=headers_a)
    assert track_cancelled.status_code == 200
    assert track_cancelled.json()["status"] == "CANCELLED"

    # SSE order tracking endpoint: unauthorized rejected, terminal order emits snapshot + done
    unauth_sse = await client.get(f"/api/orders/{order1_id}/events", headers=headers_b)
    assert unauth_sse.status_code == 403

    sse_res = await client.get(f"/api/orders/{order1_id}/events", headers=headers_a)
    assert sse_res.status_code == 200
    assert "event: order_snapshot" in sse_res.text
    assert "event: done" in sse_res.text
    assert '"status": "DELIVERED"' in sse_res.text
