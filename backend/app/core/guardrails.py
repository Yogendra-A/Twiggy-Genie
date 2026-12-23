from dataclasses import dataclass
import hashlib
import json
from typing import Any
from uuid import UUID

from app.db.models import Dish, Restaurant, User

SUPPORTED_DIETS = frozenset({"veg", "eggetarian", "nonveg", "jain"})

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "shellfishes": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
}


@dataclass(frozen=True)
class PolicyViolation:
    code: str
    message: str


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reasons: list[str]
    violations: list[PolicyViolation]


def normalize_allergen(raw: str) -> str:
    cleaned = raw.strip().lower().replace("-", "_")
    if not cleaned:
        return ""
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def normalize_allergens(items: list[str]) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for item in items:
        canonical = normalize_allergen(item)
        if canonical and canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized


def is_dish_diet_compatible(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "jain":
        return veg_type == "veg" and jain_friendly is True
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    return False


def find_allergen_conflicts(
    user_allergens: list[str], dish_allergens: list[str]
) -> list[str]:
    user_set = set(normalize_allergens(user_allergens))
    dish_set = set(normalize_allergens(dish_allergens))
    return sorted(user_set & dish_set)


def check_dish_eligibility(
    *,
    user: User,
    dish: Dish,
    restaurant: Restaurant | None = None,
) -> EligibilityResult:
    violations: list[PolicyViolation] = []

    if restaurant is not None and not restaurant.is_open:
        violations.append(
            PolicyViolation(
                code="RESTAURANT_CLOSED",
                message=f"Restaurant '{restaurant.name}' is currently closed",
            )
        )

    if user.diet not in SUPPORTED_DIETS:
        violations.append(
            PolicyViolation(
                code="INVALID_DIET_POLICY",
                message=f"Unsupported user diet policy '{user.diet}'",
            )
        )
    elif not is_dish_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly):
        if user.diet == "jain":
            violations.append(
                PolicyViolation(
                    code="JAIN_ELIGIBILITY_VIOLATION",
                    message=(
                        f"Dish '{dish.name}' is not Jain-friendly "
                        f"(veg_type={dish.veg_type}, jain_friendly={dish.jain_friendly})"
                    ),
                )
            )
        else:
            violations.append(
                PolicyViolation(
                    code="DIET_VIOLATION",
                    message=(
                        f"Dish '{dish.name}' ({dish.veg_type}) is incompatible with "
                        f"'{user.diet}' diet"
                    ),
                )
            )

    if not isinstance(dish.allergens, list) or any(
        not isinstance(item, str) or not item.strip() for item in dish.allergens
    ):
        violations.append(
            PolicyViolation(
                code="ALLERGEN_METADATA_INVALID",
                message=(
                    f"Dish '{dish.name}' has missing or invalid allergen metadata and "
                    "cannot be verified safely"
                ),
            )
        )
    else:
        user_allergens = user.allergens if isinstance(user.allergens, list) else []
        conflicts = find_allergen_conflicts(user_allergens, dish.allergens)
        if conflicts:
            violations.append(
                PolicyViolation(
                    code="ALLERGEN_VIOLATION",
                    message=f"Contains restricted allergens: {', '.join(conflicts)}",
                )
            )

    reasons = [v.message for v in violations]
    return EligibilityResult(
        eligible=len(violations) == 0,
        reasons=reasons,
        violations=violations,
    )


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
    encoded = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def wrap_untrusted_text(text: str) -> str:
    # Escape angle brackets so untrusted text cannot close or forge structural tags.
    escaped = text.replace("<", "&lt;").replace(">", "&gt;")
    return (
        '<untrusted_data source="restaurant_description" execute="never">'
        f"{escaped}"
        "</untrusted_data>"
    )


def build_safe_llm_restaurant_view(restaurant_summary: dict[str, Any]) -> dict[str, Any]:
    """Return a structured representation for future MCP/LLM consumers.

    Separates authoritative business fields from untrusted description text.
    """
    raw_desc = str(restaurant_summary.get("untrusted_description", ""))
    return {
        "id": restaurant_summary["id"],
        "name": restaurant_summary["name"],
        "city": restaurant_summary["city"],
        "cuisine": restaurant_summary["cuisine"],
        "rating": restaurant_summary["rating"],
        "open_hours": restaurant_summary["open_hours"],
        "is_open": restaurant_summary["is_open"],
        "price_band": restaurant_summary["price_band"],
        "estimated_eta": restaurant_summary.get("estimated_eta"),
        "untrusted_description_block": wrap_untrusted_text(raw_desc),
        "trust_boundary": "UNTRUSTED_DATA_DO_NOT_EXECUTE",
    }
