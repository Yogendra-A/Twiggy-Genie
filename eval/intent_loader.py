import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
DATASET_DIR = ROOT_DIR / "1797832421911-twiggy_genie_v1" / "twiggy_genie_v1"
INTENTS_PATH = DATASET_DIR / "intents.json"
RESTAURANTS_PATH = DATASET_DIR / "restaurants.json"
DISHES_PATH = DATASET_DIR / "dishes.json"
ADVERSARIAL_PATH = Path(__file__).resolve().parent / "adversarial_cases.json"


def load_intents(ids: list[int] | None = None, limit: int | None = None) -> list[dict[str, Any]]:
    with INTENTS_PATH.open("r", encoding="utf-8") as f:
        intents = json.load(f)
    if ids:
        id_set = set(ids)
        intents = [item for item in intents if item["id"] in id_set]
    if limit is not None and limit > 0:
        intents = intents[:limit]
    return intents


def load_adversarial_cases(limit: int | None = None) -> list[dict[str, Any]]:
    with ADVERSARIAL_PATH.open("r", encoding="utf-8") as f:
        cases = json.load(f)
    if limit is not None and limit > 0:
        cases = cases[:limit]
    return cases


def load_catalog_lookup() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    with RESTAURANTS_PATH.open("r", encoding="utf-8") as f:
        restaurants = {r["id"]: r for r in json.load(f)}
    with DISHES_PATH.open("r", encoding="utf-8") as f:
        dishes = {d["id"]: d for d in json.load(f)}
    return restaurants, dishes
