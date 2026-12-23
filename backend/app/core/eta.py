from dataclasses import dataclass
import math


EARTH_RADIUS_KM = 6371.0

# Documented city-center coordinates used when a user profile lacks valid coordinates.
CITY_CENTER_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


@dataclass(frozen=True)
class ETAEstimate:
    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    coordinate_source: str
    methodology: str


def _is_valid_coords(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    lat1_rad = math.radians(lat1)
    lng1_rad = math.radians(lng1)
    lat2_rad = math.radians(lat2)
    lng2_rad = math.radians(lng2)

    dlat = lat2_rad - lat1_rad
    dlng = lng2_rad - lng1_rad

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlng / 2) ** 2
    )
    c = 2 * math.asin(min(1.0, math.sqrt(a)))
    return EARTH_RADIUS_KM * c


def resolve_user_coordinates(
    *,
    user_lat: float | None,
    user_lng: float | None,
    city: str | None,
    restaurant_lat: float,
    restaurant_lng: float,
) -> tuple[float, float, str]:
    if _is_valid_coords(user_lat, user_lng):
        return float(user_lat), float(user_lng), "user_coordinates"

    if city:
        center = CITY_CENTER_COORDS.get(city.strip().lower())
        if center is not None:
            return center[0], center[1], "city_center_fallback"

    return restaurant_lat, restaurant_lng, "restaurant_fallback"


def estimate_delivery_eta(
    *,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None,
    user_lng: float | None,
    user_city: str | None,
    prep_minutes_list: list[int],
    speed_kmph: float = 20.0,
) -> ETAEstimate:
    """Estimate delivery ETA as max concurrent prep time + Haversine travel duration.

    This is a deterministic straight-line approximation, not road-routing or live traffic.
    """
    if not _is_valid_coords(restaurant_lat, restaurant_lng):
        raise ValueError("Restaurant coordinates are invalid")
    if speed_kmph <= 0 or not math.isfinite(speed_kmph):
        raise ValueError("Travel speed must be positive")

    prep_minutes = max(prep_minutes_list) if prep_minutes_list else 20
    dest_lat, dest_lng, coord_source = resolve_user_coordinates(
        user_lat=user_lat,
        user_lng=user_lng,
        city=user_city,
        restaurant_lat=restaurant_lat,
        restaurant_lng=restaurant_lng,
    )

    distance_km = round(
        haversine_km(restaurant_lat, restaurant_lng, dest_lat, dest_lng), 2
    )
    travel_minutes = math.ceil((distance_km / speed_kmph) * 60) if distance_km > 0 else 0
    eta_minutes = prep_minutes + travel_minutes

    return ETAEstimate(
        eta_minutes=eta_minutes,
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        distance_km=distance_km,
        coordinate_source=coord_source,
        methodology=(
            f"max_concurrent_prep({prep_minutes}m) + "
            f"haversine_travel({distance_km}km @ {speed_kmph}km/h)"
        ),
    )
