from datetime import datetime, timedelta, timezone
import uuid

import httpx
import jwt
import pytest

from app.config import get_settings
from app.core.security import create_access_token, decode_access_token


def _unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


@pytest.mark.asyncio
async def test_register_and_login_flow(client: httpx.AsyncClient) -> None:
    email = _unique_email("reg")
    payload = {
        "name": "Aarav Sharma",
        "email": f"  {email.upper()}  ",
        "password": "StrongPassword123!",
        "delivery_address": "12 MG Road, Indiranagar",
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": ["Peanut", "dairy", "peanut"],
        "default_budget": 600,
    }
    res = await client.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == email
    assert body["user"]["diet"] == "veg"
    assert body["user"]["allergens"] == ["peanut", "dairy"]
    assert body["user"]["default_budget"] == 600
    assert "password_hash" not in body["user"]

    login_res = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200, login_res.text
    login_body = login_res.json()
    assert login_body["access_token"]
    assert login_body["user"]["id"] == body["user"]["id"]
    assert "password_hash" not in login_body["user"]


@pytest.mark.asyncio
async def test_duplicate_email_rejected(client: httpx.AsyncClient) -> None:
    email = _unique_email("dup")
    payload = {
        "name": "Priya Nair",
        "email": email,
        "password": "StrongPassword123!",
        "city": "Chennai",
        "diet": "eggetarian",
    }
    first = await client.post("/api/auth/register", json=payload)
    assert first.status_code == 201

    second = await client.post("/api/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.asyncio
async def test_invalid_credentials_rejected(client: httpx.AsyncClient) -> None:
    email = _unique_email("badlogin")
    await client.post(
        "/api/auth/register",
        json={
            "name": "Rohan",
            "email": email,
            "password": "CorrectPassword123!",
            "city": "Pune",
            "diet": "nonveg",
        },
    )

    wrong_pw = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    unknown_user = await client.post(
        "/api/auth/login",
        json={"email": _unique_email("missing"), "password": "AnyPassword123!"},
    )
    assert unknown_user.status_code == 401


@pytest.mark.asyncio
async def test_expired_and_invalid_bearer_tokens(client: httpx.AsyncClient) -> None:
    no_auth = await client.get("/api/profile")
    assert no_auth.status_code == 401

    bad_token = await client.get(
        "/api/profile", headers={"Authorization": "Bearer not.a.valid.jwt"}
    )
    assert bad_token.status_code == 401
    assert bad_token.json()["error"]["code"] == "INVALID_TOKEN"

    settings = get_settings()
    expired_payload = {
        "sub": str(uuid.uuid4()),
        "is_eval": False,
        "scope": "user",
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(
        expired_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    expired_res = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert expired_res.status_code == 401
    assert expired_res.json()["error"]["code"] == "INVALID_TOKEN"

    unknown_sub_token = create_access_token(user_id=uuid.uuid4())
    unknown_sub_res = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {unknown_sub_token}"}
    )
    assert unknown_sub_res.status_code == 401


@pytest.mark.asyncio
async def test_profile_access_update_and_cross_user_isolation(
    client: httpx.AsyncClient,
) -> None:
    res_a = await client.post(
        "/api/auth/register",
        json={
            "name": "User A",
            "email": _unique_email("usera"),
            "password": "Password123!",
            "city": "Bengaluru",
            "diet": "jain",
            "allergens": ["peanut"],
            "default_budget": 400,
        },
    )
    res_b = await client.post(
        "/api/auth/register",
        json={
            "name": "User B",
            "email": _unique_email("userb"),
            "password": "Password123!",
            "city": "Mumbai",
            "diet": "nonveg",
            "allergens": ["shellfish"],
            "default_budget": 900,
        },
    )
    assert res_a.status_code == 201
    assert res_b.status_code == 201

    token_a = res_a.json()["access_token"]
    token_b = res_b.json()["access_token"]
    user_b_id = res_b.json()["user"]["id"]

    # Attempting to pass another user's id or forbidden fields is rejected
    hijack_attempt = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"id": user_b_id, "name": "Hacked"},
    )
    assert hijack_attempt.status_code == 422

    # User A updates own profile
    patch_a = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "name": "User A Updated",
            "delivery_address": "100 Feet Road, HAL 2nd Stage",
            "default_budget": 750,
            "allergens": ["peanut", "soy"],
        },
    )
    assert patch_a.status_code == 200
    assert patch_a.json()["name"] == "User A Updated"
    assert patch_a.json()["default_budget"] == 750
    assert patch_a.json()["allergens"] == ["peanut", "soy"]
    assert "password_hash" not in patch_a.json()

    # User B's profile remains completely untouched
    profile_b = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {token_b}"}
    )
    assert profile_b.status_code == 200
    assert profile_b.json()["name"] == "User B"
    assert profile_b.json()["city"] == "Mumbai"
    assert profile_b.json()["diet"] == "nonveg"
    assert profile_b.json()["default_budget"] == 900


@pytest.mark.asyncio
async def test_invalid_diet_and_budget_rejected(client: httpx.AsyncClient) -> None:
    bad_diet = await client.post(
        "/api/auth/register",
        json={
            "name": "Invalid Diet",
            "email": _unique_email("baddiet"),
            "password": "Password123!",
            "city": "Delhi",
            "diet": "vegan",
        },
    )
    assert bad_diet.status_code == 422

    bad_budget = await client.post(
        "/api/auth/register",
        json={
            "name": "Invalid Budget",
            "email": _unique_email("badbudget"),
            "password": "Password123!",
            "city": "Delhi",
            "diet": "veg",
            "default_budget": 0,
        },
    )
    assert bad_budget.status_code == 422

    eval_bad = await client.post(
        "/api/eval/token",
        json={
            "diet": "keto",
            "allergens": [],
            "city": "Bengaluru",
            "budget": -100,
        },
    )
    assert eval_bad.status_code == 422


@pytest.mark.asyncio
async def test_eval_token_creation_and_isolation(client: httpx.AsyncClient) -> None:
    res1 = await client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    res2 = await client.post(
        "/api/eval/token",
        json={
            "diet": "jain",
            "allergens": ["dairy", "gluten"],
            "city": "Hyderabad",
            "budget": 800,
        },
    )
    assert res1.status_code == 200
    assert res2.status_code == 200

    token1 = res1.json()["token"]
    token2 = res2.json()["token"]
    assert token1 != token2

    claims1 = decode_access_token(token1)
    claims2 = decode_access_token(token2)
    assert claims1["is_eval"] is True
    assert claims1["scope"] == "eval"
    assert claims1["exp"] > claims1["iat"]
    assert claims1["sub"] != claims2["sub"]

    p1 = await client.get("/api/profile", headers={"Authorization": f"Bearer {token1}"})
    p2 = await client.get("/api/profile", headers={"Authorization": f"Bearer {token2}"})
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert p1.json()["id"] != p2.json()["id"]
    assert p1.json()["is_eval"] is True
    assert p1.json()["diet"] == "veg"
    assert p1.json()["allergens"] == ["peanut"]
    assert p1.json()["city"] == "Bengaluru"
    assert p1.json()["default_budget"] == 500
    assert p2.json()["diet"] == "jain"
    assert p2.json()["city"] == "Hyderabad"
    assert p2.json()["default_budget"] == 800
