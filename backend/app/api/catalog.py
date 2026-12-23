from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import DietType
from app.schemas.commerce import (
    RestaurantMenuResponse,
    RestaurantSearchParams,
    RestaurantSearchResponse,
)
from app.services.catalog_service import get_menu, search_restaurants

router = APIRouter(tags=["catalog"])


@router.get("/restaurants", response_model=RestaurantSearchResponse)
async def list_restaurants(
    city: str | None = Query(default=None),
    query: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    diet: DietType | None = Query(default=None),
    allergens: list[str] | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_price: int | None = Query(default=None, gt=0),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    price_band: int | None = Query(default=None, ge=1, le=4),
    only_open: bool = Query(default=True),
    respect_user_constraints: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RestaurantSearchResponse:
    params = RestaurantSearchParams(
        city=city,
        query=query,
        cuisine=cuisine,
        diet=diet,
        allergens=allergens,
        min_rating=min_rating,
        max_price=max_price,
        max_spice=max_spice,
        max_eta=max_eta,
        price_band=price_band,
        only_open=only_open,
        respect_user_constraints=respect_user_constraints,
        limit=limit,
        offset=offset,
    )
    return await search_restaurants(db, current_user, params)


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
async def get_restaurant_menu(
    restaurant_id: str,
    veg_type: str | None = Query(default=None, pattern="^(veg|egg|nonveg)$"),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    query: str | None = Query(default=None),
    eligible_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RestaurantMenuResponse:
    return await get_menu(
        db,
        current_user,
        restaurant_id,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        max_spice=max_spice,
        query=query,
        eligible_only=eligible_only,
    )
