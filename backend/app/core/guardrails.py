from dataclasses import dataclass
import hashlib
import json
from uuid import UUID

from app.db.models import Dish, Restaurant, User


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reasons: list[str]


def is_dish_diet_compatible(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "jain":
        return veg_type == "veg" and jain_friendly is True
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return True
    return False


def find_allergen_conflicts(
    user_allergens: list[str], dish_allergens: list[str]
) -> list[str]:
    user_set = {a.strip().lower() for a in user_allergens if a.strip()}
    dish_set = {a.strip().lower() for a in dish_allergens if a.strip()}
    return sorted(user_set & dish_set)


def check_dish_eligibility(
    *,
    user: User,
    dish: Dish,
    restaurant: Restaurant | None = None,
) -> EligibilityResult:
    reasons: list[str] = []

    if restaurant is not None and not restaurant.is_open:
        reasons.append("Restaurant is currently closed")

    if not is_dish_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly):
        reasons.append(
            f"Incompatible with {user.diet} diet (dish is {dish.veg_type}, jain_friendly={dish.jain_friendly})"
        )

    conflicts = find_allergen_conflicts(user.allergens, dish.allergens)
    if conflicts:
        reasons.append(f"Contains restricted allergens: {', '.join(conflicts)}")

    return EligibilityResult(eligible=len(reasons) == 0, reasons=reasons)


def compute_cart_hash(
    *,
    user_id: UUID,
    restaurant_id: str | None,
    items: list[tuple[str, int, int]],
) -> str:
    canonical = {
        "user_id": str(user_id),
        "restaurant_id": restaurant_id,
        "items": sorted(items, key=lambda x: x[0]),
    }
    encoded = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
