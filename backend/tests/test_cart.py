import asyncio

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Restaurant
from app.db.seed import seed_dataset


async def _create_eval_headers(
    client: httpx.AsyncClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 500,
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
async def test_cart_crud_totals_budget_and_validation(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    # Find an open restaurant and two veg peanut-free dishes
    open_rest = await db_session.scalar(
        select(Restaurant).where(Restaurant.is_open.is_(True)).order_by(Restaurant.id.asc())
    )
    assert open_rest is not None
    dishes = (
        await db_session.scalars(
            select(Dish)
            .where(Dish.restaurant_id == open_rest.id, Dish.veg_type == "veg")
            .order_by(Dish.id.asc())
        )
    ).all()
    safe_dishes = [d for d in dishes if "peanut" not in d.allergens]
    assert len(safe_dishes) >= 2
    d1, d2 = safe_dishes[0], safe_dishes[1]

    headers = await _create_eval_headers(
        client, diet="veg", allergens=["peanut"], city=open_rest.city, budget=100
    )

    # Empty cart
    empty_res = await client.get("/api/cart", headers=headers)
    assert empty_res.status_code == 200
    assert empty_res.json()["items"] == []
    assert empty_res.json()["subtotal"] == 0

    # Add items
    add1 = await client.post(
        "/api/cart/items",
        json={"dish_id": d1.id, "quantity": 2},
        headers=headers,
    )
    assert add1.status_code == 201, add1.text
    body1 = add1.json()
    assert body1["subtotal"] == d1.price * 2
    assert body1["budget_status"]["is_over_budget"] is True
    assert body1["budget_status"]["default_budget"] == 100
    assert body1["budget_status"]["warning"] is not None

    add2 = await client.post(
        "/api/cart/items",
        json={"dish_id": d2.id, "quantity": 1},
        headers=headers,
    )
    assert add2.status_code == 201
    assert add2.json()["subtotal"] == (d1.price * 2) + d2.price

    item1_id = next(i["id"] for i in add2.json()["items"] if i["dish_id"] == d1.id)

    # Update quantity
    patch_res = await client.patch(
        f"/api/cart/items/{item1_id}",
        json={"quantity": 3},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["subtotal"] == (d1.price * 3) + d2.price

    # Invalid quantity rejected
    bad_qty = await client.post(
        "/api/cart/items",
        json={"dish_id": d1.id, "quantity": 0},
        headers=headers,
    )
    assert bad_qty.status_code == 422

    too_many = await client.post(
        "/api/cart/items",
        json={"dish_id": d1.id, "quantity": 99},
        headers=headers,
    )
    assert too_many.status_code == 422

    # Unknown dish rejected
    unknown_dish = await client.post(
        "/api/cart/items",
        json={"dish_id": "D9999", "quantity": 1},
        headers=headers,
    )
    assert unknown_dish.status_code == 404

    # Remove single item
    del_item = await client.delete(f"/api/cart/items/{item1_id}", headers=headers)
    assert del_item.status_code == 200
    assert del_item.json()["subtotal"] == d2.price

    # Clear cart
    clear_res = await client.delete("/api/cart", headers=headers)
    assert clear_res.status_code == 200
    assert clear_res.json()["items"] == []
    assert clear_res.json()["restaurant_id"] is None


@pytest.mark.asyncio
async def test_cart_mixed_restaurant_closed_diet_allergen_and_isolation(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)

    open_rests = (
        await db_session.scalars(
            select(Restaurant).where(Restaurant.is_open.is_(True)).order_by(Restaurant.id.asc())
        )
    ).all()
    r1, r2 = open_rests[0], open_rests[1]
    d_r1 = await db_session.scalar(
        select(Dish).where(Dish.restaurant_id == r1.id, Dish.veg_type == "veg")
    )
    d_r2 = await db_session.scalar(
        select(Dish).where(Dish.restaurant_id == r2.id, Dish.veg_type == "veg")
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
    assert d_r1 and d_r2 and nonveg_dish and peanut_dish and closed_dish

    headers_a = await _create_eval_headers(client, diet="veg", allergens=["peanut"])
    headers_b = await _create_eval_headers(client, diet="nonveg", allergens=[])

    # Closed restaurant rejected
    closed_res = await client.post(
        "/api/cart/items",
        json={"dish_id": closed_dish.id, "quantity": 1},
        headers=headers_b,
    )
    assert closed_res.status_code == 400
    assert closed_res.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Diet violation rejected
    diet_res = await client.post(
        "/api/cart/items",
        json={"dish_id": nonveg_dish.id, "quantity": 1},
        headers=headers_a,
    )
    assert diet_res.status_code == 422
    assert diet_res.json()["error"]["code"] == "DIET_OR_ALLERGEN_VIOLATION"

    # Allergen violation rejected
    allergen_res = await client.post(
        "/api/cart/items",
        json={"dish_id": peanut_dish.id, "quantity": 1},
        headers=headers_a,
    )
    assert allergen_res.status_code == 422
    assert allergen_res.json()["error"]["code"] == "DIET_OR_ALLERGEN_VIOLATION"

    # Add from r1
    add_r1 = await client.post(
        "/api/cart/items",
        json={"dish_id": d_r1.id, "quantity": 1},
        headers=headers_b,
    )
    assert add_r1.status_code == 201
    item_id_b = add_r1.json()["items"][0]["id"]

    # Mixed restaurant rejected unless replace_cart=True
    mixed_res = await client.post(
        "/api/cart/items",
        json={"dish_id": d_r2.id, "quantity": 1},
        headers=headers_b,
    )
    assert mixed_res.status_code == 409
    assert mixed_res.json()["error"]["code"] == "MIXED_RESTAURANT_CART"

    replace_res = await client.post(
        "/api/cart/items",
        json={"dish_id": d_r2.id, "quantity": 1, "replace_cart": True},
        headers=headers_b,
    )
    assert replace_res.status_code == 201
    assert replace_res.json()["restaurant_id"] == r2.id

    # Cross-user cart item mutation rejected
    cross_patch = await client.patch(
        f"/api/cart/items/{item_id_b}",
        json={"quantity": 2},
        headers=headers_a,
    )
    assert cross_patch.status_code == 404


@pytest.mark.asyncio
async def test_cart_concurrent_mutations(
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
    headers = await _create_eval_headers(client, diet="veg", allergens=[])

    # Fire 5 concurrent add_to_cart requests for the same dish
    responses = await asyncio.gather(
        *[
            client.post(
                "/api/cart/items",
                json={"dish_id": dish.id, "quantity": 1},
                headers=headers,
            )
            for _ in range(5)
        ]
    )
    assert all(r.status_code == 201 for r in responses)

    cart_res = await client.get("/api/cart", headers=headers)
    assert cart_res.status_code == 200
    cart_body = cart_res.json()
    assert len(cart_body["items"]) == 1
    assert cart_body["items"][0]["quantity"] == 5
    assert cart_body["subtotal"] == dish.price * 5
