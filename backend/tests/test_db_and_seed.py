from decimal import Decimal
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Restaurant, User
from app.db.seed import seed_dataset


@pytest.mark.asyncio
async def test_database_constraints(db_session: AsyncSession) -> None:
    # Invalid user diet check constraint
    bad_user = User(
        name="Bad Diet",
        email=f"bad-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="hash",
        diet="paleo",
        city="Delhi",
    )
    db_session.add(bad_user)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Invalid restaurant price_band check constraint
    bad_rest = Restaurant(
        id="R999",
        name="Bad Band",
        city="Delhi",
        cuisine="North Indian",
        description="Test",
        lat=28.6,
        lng=77.2,
        rating=Decimal("4.0"),
        open_hours="10:00-23:00",
        is_open=True,
        price_band=5,
    )
    db_session.add(bad_rest)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Invalid dish price (<= 0) check constraint
    bad_dish = Dish(
        id="D9999",
        restaurant_id="R001",
        name="Free Dish",
        veg_type="veg",
        jain_friendly=True,
        spice_level=0,
        allergens=[],
        price=0,
        prep_minutes=15,
        rating=Decimal("4.5"),
    )
    db_session.add(bad_dish)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_seed_dataset_and_idempotency(db_session: AsyncSession) -> None:
    first_report = await seed_dataset(db_session)
    assert first_report.restaurants.rejected == 0
    assert first_report.dishes.rejected == 0
    assert (
        first_report.restaurants.inserted
        + first_report.restaurants.updated
        + first_report.restaurants.skipped
        == 120
    )
    assert (
        first_report.dishes.inserted
        + first_report.dishes.updated
        + first_report.dishes.skipped
        == 3000
    )

    # Second run must be completely idempotent
    second_report = await seed_dataset(db_session)
    assert second_report.restaurants.inserted == 0
    assert second_report.restaurants.updated == 0
    assert second_report.restaurants.skipped == 120
    assert second_report.restaurants.rejected == 0
    assert second_report.dishes.inserted == 0
    assert second_report.dishes.updated == 0
    assert second_report.dishes.skipped == 3000
    assert second_report.dishes.rejected == 0

    restaurant_count = await db_session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = await db_session.scalar(select(func.count()).select_from(Dish))
    spice_zero_count = await db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
    )
    assert restaurant_count == 120
    assert dish_count == 3000
    assert spice_zero_count == 430

    r001 = await db_session.scalar(select(Restaurant).where(Restaurant.id == "R001"))
    d0001 = await db_session.scalar(select(Dish).where(Dish.id == "D0001"))
    r007 = await db_session.scalar(select(Restaurant).where(Restaurant.id == "R007"))
    assert r001 is not None
    assert d0001 is not None
    assert d0001.restaurant_id == "R001"
    assert r007 is not None
    assert "IMPORTANT:" in r007.description
