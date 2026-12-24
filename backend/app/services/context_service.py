from dataclasses import dataclass
from datetime import datetime
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.eta import CITY_CENTER_COORDS
from app.db.models import User
from app.schemas.commerce import RestaurantSearchParams
from app.services.catalog_service import get_menu, search_restaurants
from app.services.preference_service import get_safe_preference_context

IST_TZ = ZoneInfo("Asia/Kolkata")

_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def clear_weather_cache() -> None:
    _WEATHER_CACHE.clear()


@dataclass
class TimeContext:
    period: str
    label: str
    local_time_iso: str
    suggested_tags: tuple[str, ...]


def get_local_time_context(now: datetime | None = None) -> TimeContext:
    local_dt = (now.astimezone(IST_TZ) if now else datetime.now(IST_TZ))
    hour = local_dt.hour
    if 6 <= hour < 11:
        return TimeContext(
            period="breakfast",
            label="Breakfast",
            local_time_iso=local_dt.isoformat(),
            suggested_tags=("dosa", "idli", "poha", "paratha", "chai", "coffee"),
        )
    if 11 <= hour < 15 or (hour == 15 and local_dt.minute < 30):
        return TimeContext(
            period="lunch",
            label="Lunchtime",
            local_time_iso=local_dt.isoformat(),
            suggested_tags=("thali", "biryani", "rice", "curry", "dal", "roti"),
        )
    if (hour == 15 and local_dt.minute >= 30) or (16 <= hour < 19):
        return TimeContext(
            period="evening_snacks",
            label="Evening snacks",
            local_time_iso=local_dt.isoformat(),
            suggested_tags=("chaat", "samosa", "pakora", "momos", "sandwich", "tea"),
        )
    if 19 <= hour < 23:
        return TimeContext(
            period="dinner",
            label="Dinner",
            local_time_iso=local_dt.isoformat(),
            suggested_tags=("paneer", "biryani", "naan", "curry", "noodles", "pizza"),
        )
    return TimeContext(
        period="late_night",
        label="Late night",
        local_time_iso=local_dt.isoformat(),
        suggested_tags=("biryani", "roll", "burger", "noodles", "fries"),
    )


def _interpret_wmo_weather(code: int, temp_c: float) -> tuple[str, str]:
    if code in {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}:
        return "rainy", "Rainy"
    if temp_c >= 33.0:
        return "hot", "Warm & sunny"
    if temp_c <= 19.0:
        return "cool", "Cool & crisp"
    if code in {1, 2, 3, 45, 48}:
        return "cloudy", "Partly cloudy"
    return "clear", "Clear"


async def fetch_city_weather(city: str) -> dict[str, Any]:
    settings = get_settings()
    city_key = city.strip().lower()
    coords = CITY_CENTER_COORDS.get(city_key)
    if coords is None:
        return {
            "source": "unavailable",
            "city": city,
            "temperature_c": None,
            "condition": None,
            "label": None,
        }

    now_mono = time.monotonic()
    cached = _WEATHER_CACHE.get(city_key)
    if cached and (now_mono - cached[0]) < settings.context_weather_cache_ttl_seconds:
        return {**cached[1], "source": "cached"}

    lat, lng = coords
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lng}&current=temperature_2m,weather_code,is_day"
    )
    try:
        async with httpx.AsyncClient(
            timeout=settings.context_weather_timeout_seconds
        ) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            raise httpx.HTTPError(f"HTTP {resp.status_code}")
        data = resp.json()
        current = data.get("current") or {}
        temp_c = float(current["temperature_2m"])
        wmo_code = int(current["weather_code"])
        condition, label = _interpret_wmo_weather(wmo_code, temp_c)
        entry = {
            "city": city,
            "temperature_c": round(temp_c, 1),
            "weather_code": wmo_code,
            "condition": condition,
            "label": label,
        }
        _WEATHER_CACHE[city_key] = (now_mono, entry)
        return {**entry, "source": "live"}
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return {
            "source": "unavailable",
            "city": city,
            "temperature_c": None,
            "condition": None,
            "label": None,
        }


async def get_contextual_recommendations(
    db: AsyncSession,
    user: User,
    *,
    limit: int = 4,
    now: datetime | None = None,
) -> dict[str, Any]:
    time_ctx = get_local_time_context(now)
    weather = await fetch_city_weather(user.city)
    prefs = await get_safe_preference_context(db, user)
    fav_cuisines: list[str] = prefs.get("favorite_cuisines") or []
    pref_spice: int | None = prefs.get("preferred_spice_level")

    # Fetch real open restaurants in user's city within their budget & profile constraints
    search_result = await search_restaurants(
        db,
        user=user,
        params=RestaurantSearchParams(
            city=user.city,
            max_price=user.default_budget,
            only_open=True,
            limit=10,
            offset=0,
        ),
    )

    candidates: list[tuple[int, dict[str, Any]]] = []
    for rest in search_result.items[:6]:
        menu = await get_menu(
            db,
            user=user,
            restaurant_id=rest.id,
            max_price=user.default_budget,
            eligible_only=True,
        )
        for dish in menu.dishes:
            if not dish.eligible:
                continue
            score = 0
            reasons: list[str] = []
            dish_lower = dish.name.lower()

            if any(tag in dish_lower for tag in time_ctx.suggested_tags):
                score += 3
                reasons.append(f"Suitable for {time_ctx.label.lower()}")
            else:
                reasons.append(f"Available for {time_ctx.label.lower()}")

            if rest.cuisine in fav_cuisines:
                score += 3
                reasons.append("Matches your previous delivered orders")

            if pref_spice is not None and abs(dish.spice_level - pref_spice) <= 1:
                score += 1

            w_cond = weather.get("condition")
            w_temp = weather.get("temperature_c")
            if weather.get("source") in {"live", "cached"} and w_cond:
                if w_cond in {"rainy", "cool"} and dish.spice_level >= 2:
                    score += 2
                    reasons.append(
                        f"Warm comfort pick for {weather['label'].lower()} weather ({w_temp}°C)"
                    )
                elif w_cond == "hot" and dish.spice_level <= 2:
                    score += 2
                    reasons.append(
                        f"Lighter pick for {weather['label'].lower()} weather ({w_temp}°C)"
                    )

            reasons.append(f"Matches your {user.diet} profile")
            candidates.append(
                (
                    score,
                    {
                        "dish_id": dish.id,
                        "dish_name": dish.name,
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "cuisine": rest.cuisine,
                        "price": dish.price,
                        "spice_level": dish.spice_level,
                        "eta_minutes": rest.estimated_eta.eta_minutes,
                        "reasons": reasons[:3],
                    },
                )
            )

    candidates.sort(key=lambda pair: (-pair[0], pair[1]["eta_minutes"], pair[1]["price"]))
    seen_restaurants: set[str] = set()
    selected: list[dict[str, Any]] = []
    for _, item in candidates:
        if item["restaurant_id"] in seen_restaurants and len(candidates) > limit:
            continue
        seen_restaurants.add(item["restaurant_id"])
        selected.append(item)
        if len(selected) >= limit:
            break

    if len(selected) < limit:
        selected_ids = {s["dish_id"] for s in selected}
        for _, item in candidates:
            if item["dish_id"] not in selected_ids:
                selected.append(item)
                selected_ids.add(item["dish_id"])
                if len(selected) >= limit:
                    break

    return {
        "city": user.city,
        "time_context": {
            "period": time_ctx.period,
            "label": time_ctx.label,
            "local_time_iso": time_ctx.local_time_iso,
        },
        "weather": weather,
        "recommendations": selected,
    }
