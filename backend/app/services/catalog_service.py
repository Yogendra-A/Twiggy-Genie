from sqlalchemy import and_, exists, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.eta import estimate_delivery_eta
from app.core.exceptions import AppError
from app.core.guardrails import check_dish_eligibility, normalize_allergens
from app.db.models import Dish, Restaurant, User
from app.schemas.commerce import (
    DishMenuItem,
    ETAInfo,
    RestaurantMenuResponse,
    RestaurantSearchParams,
    RestaurantSearchResponse,
    RestaurantSummary,
)


def _diet_conditions(diet: str | None) -> list:
    if diet == "jain":
        return [Dish.veg_type == "veg", Dish.jain_friendly.is_(True)]
    if diet == "veg":
        return [Dish.veg_type == "veg"]
    if diet == "eggetarian":
        return [Dish.veg_type.in_(["veg", "egg"])]
    return []


def _allergen_conditions(allergens: list[str]) -> list:
    cleaned = normalize_allergens(allergens)
    return [not_(Dish.allergens.contains([item])) for item in cleaned]


def _restaurant_summary(
    restaurant: Restaurant,
    user: User,
    prep_minutes: int,
    speed_kmph: float,
) -> RestaurantSummary:
    eta = estimate_delivery_eta(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.lat,
        user_lng=user.lng,
        user_city=user.city,
        prep_minutes_list=[prep_minutes],
        speed_kmph=speed_kmph,
    )
    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        untrusted_description=restaurant.description,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=float(restaurant.rating),
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        estimated_eta=ETAInfo(
            eta_minutes=eta.eta_minutes,
            prep_minutes=eta.prep_minutes,
            travel_minutes=eta.travel_minutes,
            distance_km=eta.distance_km,
            coordinate_source=eta.coordinate_source,
            methodology=eta.methodology,
        ),
    )


async def search_restaurants(
    db: AsyncSession,
    user: User,
    params: RestaurantSearchParams,
) -> RestaurantSearchResponse:
    settings = get_settings()

    effective_diet = (
        params.diet
        if params.diet is not None
        else (user.diet if params.respect_user_constraints else None)
    )
    effective_allergens = (
        params.allergens
        if params.allergens is not None
        else (user.allergens if params.respect_user_constraints else [])
    )

    dish_conditions = [Dish.restaurant_id == Restaurant.id]
    dish_conditions.extend(_diet_conditions(effective_diet))
    dish_conditions.extend(_allergen_conditions(effective_allergens))
    if params.max_price is not None:
        dish_conditions.append(Dish.price <= params.max_price)
    if params.max_spice is not None:
        dish_conditions.append(Dish.spice_level <= params.max_spice)

    stmt = select(Restaurant)

    if params.only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if params.city:
        stmt = stmt.where(Restaurant.city.ilike(f"%{params.city.strip()}%"))
    if params.cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{params.cuisine.strip()}%"))
    if params.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= params.min_rating)
    if params.price_band is not None:
        stmt = stmt.where(Restaurant.price_band == params.price_band)

    if params.query and params.query.strip():
        pattern = f"%{params.query.strip()}%"
        q_lower = params.query.strip().lower()
        dessert_keywords = (
            "gulab jamun",
            "rasmalai",
            "brownie",
            "kheer",
            "halwa",
            "ice cream",
            "cake",
            "kulfi",
            "ladoo",
            "laddu",
            "barfi",
            "payasam",
            "tiramisu",
            "pudding",
            "pastry",
            "mousse",
            "jamun",
            "rasgulla",
            "jalebi",
        )
        if q_lower in {"dessert", "desserts", "sweet", "sweets"}:
            dish_name_filter = or_(
                Dish.name.ilike(pattern),
                *[Dish.name.ilike(f"%{kw}%") for kw in dessert_keywords],
            )
        else:
            dish_name_filter = Dish.name.ilike(pattern)

        rest_matches = or_(
            Restaurant.name.ilike(pattern),
            Restaurant.cuisine.ilike(pattern),
        )
        has_any_eligible_dish = exists(select(1).where(*dish_conditions))
        has_matching_eligible_dish = exists(
            select(1).where(*dish_conditions, dish_name_filter)
        )
        stmt = stmt.where(
            or_(
                and_(rest_matches, has_any_eligible_dish),
                has_matching_eligible_dish,
            )
        )
    else:
        stmt = stmt.where(exists(select(1).where(*dish_conditions)))

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    candidates = (await db.scalars(stmt)).all()

    if not candidates:
        return RestaurantSearchResponse(
            total=0, limit=params.limit, offset=params.offset, items=[]
        )

    candidate_ids = [r.id for r in candidates]
    prep_rows = (
        await db.execute(
            select(Dish.restaurant_id, func.min(Dish.prep_minutes))
            .where(
                Dish.restaurant_id.in_(candidate_ids),
                *_diet_conditions(effective_diet),
                *_allergen_conditions(effective_allergens),
                *(
                    [Dish.price <= params.max_price]
                    if params.max_price is not None
                    else []
                ),
                *(
                    [Dish.spice_level <= params.max_spice]
                    if params.max_spice is not None
                    else []
                ),
            )
            .group_by(Dish.restaurant_id)
        )
    ).all()
    prep_map = {row[0]: int(row[1]) for row in prep_rows if row[1] is not None}

    summaries: list[RestaurantSummary] = []
    for restaurant in candidates:
        summary = _restaurant_summary(
            restaurant=restaurant,
            user=user,
            prep_minutes=prep_map.get(restaurant.id, 20),
            speed_kmph=settings.delivery_speed_kmph,
        )
        if params.max_eta is not None and summary.estimated_eta.eta_minutes > params.max_eta:
            continue
        summaries.append(summary)

    total = len(summaries)
    paged = summaries[params.offset : params.offset + params.limit]
    return RestaurantSearchResponse(
        total=total,
        limit=params.limit,
        offset=params.offset,
        items=paged,
    )


async def get_menu(
    db: AsyncSession,
    user: User,
    restaurant_id: str,
    *,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_price: int | None = None,
    max_spice: int | None = None,
    query: str | None = None,
    eligible_only: bool = False,
) -> RestaurantMenuResponse:
    settings = get_settings()
    restaurant = await db.scalar(
        select(Restaurant).where(Restaurant.id == restaurant_id)
    )
    if restaurant is None:
        raise AppError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found",
            status_code=404,
        )

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
    if exclude_allergens:
        for allergen in normalize_allergens(exclude_allergens):
            stmt = stmt.where(not_(Dish.allergens.contains([allergen])))
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)
    if query and query.strip():
        stmt = stmt.where(Dish.name.ilike(f"%{query.strip()}%"))

    stmt = stmt.order_by(Dish.id.asc())
    dishes = (await db.scalars(stmt)).all()

    menu_items: list[DishMenuItem] = []
    prep_times: list[int] = []
    for dish in dishes:
        eligibility = check_dish_eligibility(
            user=user, dish=dish, restaurant=restaurant
        )
        if eligible_only and not eligibility.eligible:
            continue
        prep_times.append(dish.prep_minutes)
        menu_items.append(
            DishMenuItem(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                price=dish.price,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens) if isinstance(dish.allergens, list) else [],
                spice_level=dish.spice_level,
                prep_minutes=dish.prep_minutes,
                rating=float(dish.rating),
                eligible=eligibility.eligible,
                ineligibility_reasons=eligibility.reasons,
            )
        )

    rep_prep = min(prep_times) if prep_times else 20
    rest_summary = _restaurant_summary(
        restaurant=restaurant,
        user=user,
        prep_minutes=rep_prep,
        speed_kmph=settings.delivery_speed_kmph,
    )
    return RestaurantMenuResponse(
        restaurant=rest_summary,
        total_dishes=len(menu_items),
        dishes=menu_items,
    )
