from collections import Counter
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.guardrails import check_dish_eligibility
from app.db.models import Dish, Order, OrderItem, Restaurant, User, UserPreference


async def refresh_user_preferences(db: AsyncSession, user_id: UUID) -> dict[str, Any]:
    """Derive preference memory strictly from completed (non-cancelled) past orders."""
    orders = (
        await db.scalars(
            select(Order)
            .where(Order.user_id == user_id, Order.status != "CANCELLED")
            .order_by(Order.created_at.desc())
        )
    ).all()

    if not orders:
        return {
            "favorite_cuisines": [],
            "preferred_spice_level": None,
            "frequent_dish_ids": [],
            "last_order_id": None,
            "last_order_items": [],
        }

    last_order = orders[0]
    rest_ids = {o.restaurant_id for o in orders}
    rests = {
        r.id: r
        for r in (
            await db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids)))
        ).all()
    }
    cuisine_counts: Counter[str] = Counter()
    for o in orders:
        r = rests.get(o.restaurant_id)
        if r is not None:
            cuisine_counts[r.cuisine] += 1

    order_ids = [o.id for o in orders]
    order_items = (
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id.in_(order_ids))
        )
    ).all()
    dish_counts: Counter[str] = Counter()
    for oi in order_items:
        dish_counts[oi.dish_id] += oi.quantity

    dish_ids = list(dish_counts.keys())
    dishes = {
        d.id: d
        for d in (
            await db.scalars(select(Dish).where(Dish.id.in_(dish_ids)))
        ).all()
    } if dish_ids else {}

    spice_sum = 0
    spice_n = 0
    for oi in order_items:
        d = dishes.get(oi.dish_id)
        if d is not None:
            spice_sum += d.spice_level * oi.quantity
            spice_n += oi.quantity

    fav_cuisines = [c for c, _ in cuisine_counts.most_common(3)]
    freq_dishes = [d_id for d_id, _ in dish_counts.most_common(5)]
    pref_spice = round(spice_sum / spice_n) if spice_n > 0 else None

    now = datetime.now(timezone.utc)
    await db.execute(
        pg_insert(UserPreference)
        .values(
            user_id=user_id,
            favorite_cuisines=fav_cuisines,
            preferred_spice_level=pref_spice,
            frequent_dish_ids=freq_dishes,
            last_order_id=last_order.id,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["user_id"],
            set_={
                "favorite_cuisines": fav_cuisines,
                "preferred_spice_level": pref_spice,
                "frequent_dish_ids": freq_dishes,
                "last_order_id": last_order.id,
                "updated_at": now,
            },
        )
    )
    await db.commit()

    last_items = [
        {
            "dish_id": oi.dish_id,
            "dish_name": oi.dish_name,
            "quantity": oi.quantity,
            "restaurant_id": last_order.restaurant_id,
        }
        for oi in order_items
        if oi.order_id == last_order.id
    ]
    return {
        "favorite_cuisines": fav_cuisines,
        "preferred_spice_level": pref_spice,
        "frequent_dish_ids": freq_dishes,
        "last_order_id": str(last_order.id),
        "last_order_items": last_items,
    }


async def get_safe_preference_context(
    db: AsyncSession, user: User
) -> dict[str, Any]:
    """Return preference memory annotated with current eligibility (never overrides guardrails)."""
    prefs = await refresh_user_preferences(db, user.id)
    last_items = prefs.get("last_order_items", [])
    if not last_items:
        return prefs

    dish_ids = [item["dish_id"] for item in last_items]
    dishes = {
        d.id: d
        for d in (await db.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all()
    }
    rest_ids = {item["restaurant_id"] for item in last_items}
    rests = {
        r.id: r
        for r in (
            await db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids)))
        ).all()
    }
    filtered_items = []
    for item in last_items:
        d = dishes.get(item["dish_id"])
        r = rests.get(item["restaurant_id"])
        if d is not None:
            elig = check_dish_eligibility(user=user, dish=d, restaurant=r)
            filtered_items.append(
                {**item, "currently_eligible": elig.eligible, "reasons": elig.reasons}
            )
    prefs["last_order_items"] = filtered_items
    return prefs
