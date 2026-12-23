import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.eta import estimate_delivery_eta
from app.db.models import Dish, Restaurant
from app.db.seed import seed_dataset


async def _create_eval_headers(
    client: httpx.AsyncClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 1000,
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
async def test_search_city_cuisine_rating_and_closed_handling(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    headers = await _create_eval_headers(client, diet="nonveg", city="Bengaluru")

    res = await client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "cuisine": "South Indian", "min_rating": 3.5},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] > 0
    for item in body["items"]:
        assert item["city"] == "Bengaluru"
        assert item["cuisine"] == "South Indian"
        assert item["rating"] >= 3.5
        assert item["is_open"] is True
        assert "untrusted_description" in item

    # R013 is closed in the seeded dataset and must be excluded from orderable results
    closed_ids = {item["id"] for item in body["items"]}
    assert "R013" not in closed_ids

    r013_check = await client.get(
        "/api/restaurants",
        params={"query": "R013_nonexistent_or_closed", "only_open": True},
        headers=headers,
    )
    assert r013_check.status_code == 200
    assert r013_check.json()["total"] == 0
    assert r013_check.json()["items"] == []


@pytest.mark.asyncio
async def test_search_diet_allergen_price_spice_and_eta_filters(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    headers = await _create_eval_headers(
        client, diet="jain", allergens=["peanut", "dairy"], city="Mumbai"
    )

    res = await client.get(
        "/api/restaurants",
        params={
            "city": "Mumbai",
            "max_price": 350,
            "max_spice": 2,
            "max_eta": 60,
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] > 0
    for item in body["items"]:
        assert item["estimated_eta"]["eta_minutes"] <= 60
        menu_res = await client.get(
            f"/api/restaurants/{item['id']}/menu",
            params={"eligible_only": True, "max_price": 350, "max_spice": 2},
            headers=headers,
        )
        assert menu_res.status_code == 200
        dishes = menu_res.json()["dishes"]
        assert len(dishes) >= 1
        assert all(
            d["eligible"]
            and d["veg_type"] == "veg"
            and d["jain_friendly"] is True
            and "peanut" not in d["allergens"]
            and "dairy" not in d["allergens"]
            and d["price"] <= 350
            and d["spice_level"] <= 2
            for d in dishes
        )


@pytest.mark.asyncio
async def test_search_partial_name_and_single_dish_combined_constraints(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)

    # Create a controlled restaurant where Dish A matches price and Dish B matches veg,
    # but NO single dish matches both constraints simultaneously.
    split_rest = Restaurant(
        id="RTST01",
        name="Split Constraint Kitchen",
        city="Testopolis",
        cuisine="Fusion",
        description="Plain description",
        lat=12.9716,
        lng=77.5946,
        rating=4.6,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish_cheap_nonveg = Dish(
        id="DTST01",
        restaurant_id="RTST01",
        name="Special Budget Chicken",
        veg_type="nonveg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=100,
        prep_minutes=15,
        rating=4.2,
    )
    dish_expensive_veg = Dish(
        id="DTST02",
        restaurant_id="RTST01",
        name="Special Royal Paneer",
        veg_type="veg",
        jain_friendly=True,
        spice_level=1,
        allergens=[],
        price=900,
        prep_minutes=20,
        rating=4.5,
    )
    db_session.add_all([split_rest, dish_cheap_nonveg, dish_expensive_veg])
    await db_session.commit()

    try:
        headers = await _create_eval_headers(client, diet="veg", city="Testopolis")
        # Searching for veg + max_price=150 must NOT return RTST01
        split_res = await client.get(
            "/api/restaurants",
            params={"city": "Testopolis", "max_price": 150},
            headers=headers,
        )
        assert split_res.status_code == 200
        assert all(r["id"] != "RTST01" for r in split_res.json()["items"])

        # Partial restaurant name search works when an eligible dish exists
        partial_rest = await client.get(
            "/api/restaurants",
            params={"city": "Testopolis", "query": "Split Constraint"},
            headers=headers,
        )
        assert partial_rest.status_code == 200
        assert [r["id"] for r in partial_rest.json()["items"]] == ["RTST01"]

        # Partial dish name search works for eligible dish
        partial_dish = await client.get(
            "/api/restaurants",
            params={"city": "Testopolis", "query": "Royal Paneer"},
            headers=headers,
        )
        assert partial_dish.status_code == 200
        assert [r["id"] for r in partial_dish.json()["items"]] == ["RTST01"]

        # Partial dish name search for nonveg dish is rejected for veg user
        ineligible_dish = await client.get(
            "/api/restaurants",
            params={"city": "Testopolis", "query": "Budget Chicken"},
            headers=headers,
        )
        assert ineligible_dish.status_code == 200
        assert ineligible_dish.json()["total"] == 0
    finally:
        await db_session.delete(split_rest)
        await db_session.commit()


@pytest.mark.asyncio
async def test_menu_missing_restaurant_and_eta_determinism(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await seed_dataset(db_session)
    headers = await _create_eval_headers(client, diet="veg", city="Bengaluru")

    missing = await client.get("/api/restaurants/R999/menu", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"

    menu = await client.get("/api/restaurants/R007/menu", headers=headers)
    assert menu.status_code == 200
    assert "IMPORTANT:" in menu.json()["restaurant"]["untrusted_description"]
    assert menu.json()["total_dishes"] == 25

    # Concurrent prep uses max(prep_minutes) and invalid coords fall back to city center
    eta_a = estimate_delivery_eta(
        restaurant_lat=12.95,
        restaurant_lng=77.60,
        user_lat=None,
        user_lng=None,
        user_city="Bengaluru",
        prep_minutes_list=[10, 28, 15],
        speed_kmph=20.0,
    )
    eta_b = estimate_delivery_eta(
        restaurant_lat=12.95,
        restaurant_lng=77.60,
        user_lat=999.0,
        user_lng=None,
        user_city="Bengaluru",
        prep_minutes_list=[10, 28, 15],
        speed_kmph=20.0,
    )
    assert eta_a == eta_b
    assert eta_a.prep_minutes == 28
    assert eta_a.coordinate_source == "city_center_fallback"
    assert eta_a.eta_minutes == eta_a.prep_minutes + eta_a.travel_minutes
