import asyncio
from dataclasses import asdict, dataclass
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Dish, Restaurant
from app.db.session import AsyncSessionLocal


class RestaurantSeedRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=64)
    cuisine: str = Field(min_length=1, max_length=64)
    description: str
    lat: float
    lng: float
    rating: Decimal = Field(ge=Decimal("0"), le=Decimal("5"))
    open_hours: str = Field(min_length=1, max_length=32)
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishSeedRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=16)
    restaurant_id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=160)
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: Decimal = Field(ge=Decimal("0"), le=Decimal("5"))


@dataclass
class EntityCounts:
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    rejected: int = 0


@dataclass
class SeedReport:
    restaurants: EntityCounts
    dishes: EntityCounts

    def to_dict(self) -> dict[str, dict[str, int]]:
        return {
            "restaurants": asdict(self.restaurants),
            "dishes": asdict(self.dishes),
        }


def _load_json_array(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array in {path}")
    return data


def _sync_restaurant(existing: Restaurant, row: RestaurantSeedRow) -> bool:
    changed = False
    fields = (
        "name",
        "city",
        "cuisine",
        "description",
        "lat",
        "lng",
        "rating",
        "open_hours",
        "is_open",
        "price_band",
    )
    for field in fields:
        new_val = getattr(row, field)
        if getattr(existing, field) != new_val:
            setattr(existing, field, new_val)
            changed = True
    return changed


def _sync_dish(existing: Dish, row: DishSeedRow) -> bool:
    changed = False
    fields = (
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "prep_minutes",
        "rating",
    )
    for field in fields:
        new_val = getattr(row, field)
        if getattr(existing, field) != new_val:
            setattr(existing, field, new_val)
            changed = True
    return changed


async def seed_dataset(
    session: AsyncSession,
    dataset_dir: Path | str | None = None,
) -> SeedReport:
    base_dir = Path(dataset_dir or get_settings().dataset_dir)
    restaurants_raw = _load_json_array(base_dir / "restaurants.json")
    dishes_raw = _load_json_array(base_dir / "dishes.json")

    restaurant_counts = EntityCounts()
    dish_counts = EntityCounts()

    async with session.begin():
        existing_restaurants = {
            r.id: r for r in (await session.scalars(select(Restaurant))).all()
        }
        valid_restaurant_ids: set[str] = set(existing_restaurants.keys())

        for raw in restaurants_raw:
            try:
                row = RestaurantSeedRow.model_validate(raw)
            except ValidationError:
                restaurant_counts.rejected += 1
                continue

            valid_restaurant_ids.add(row.id)
            existing = existing_restaurants.get(row.id)
            if existing is None:
                model = Restaurant(**row.model_dump())
                session.add(model)
                existing_restaurants[row.id] = model
                restaurant_counts.inserted += 1
            elif _sync_restaurant(existing, row):
                restaurant_counts.updated += 1
            else:
                restaurant_counts.skipped += 1

        await session.flush()

        existing_dishes = {d.id: d for d in (await session.scalars(select(Dish))).all()}

        for raw in dishes_raw:
            try:
                row = DishSeedRow.model_validate(raw)
            except ValidationError:
                dish_counts.rejected += 1
                continue

            if row.restaurant_id not in valid_restaurant_ids:
                dish_counts.rejected += 1
                continue

            existing = existing_dishes.get(row.id)
            if existing is None:
                model = Dish(**row.model_dump())
                session.add(model)
                existing_dishes[row.id] = model
                dish_counts.inserted += 1
            elif _sync_dish(existing, row):
                dish_counts.updated += 1
            else:
                dish_counts.skipped += 1

    return SeedReport(restaurants=restaurant_counts, dishes=dish_counts)


async def _main() -> None:
    async with AsyncSessionLocal() as session:
        report = await seed_dataset(session)
        print(json.dumps(report.to_dict(), indent=2))


if __name__ == "__main__":
    asyncio.run(_main())
