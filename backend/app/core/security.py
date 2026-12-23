from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from jwt import InvalidTokenError

from app.config import get_settings
from app.core.exceptions import AppError

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    *,
    user_id: UUID,
    is_eval: bool = False,
    expires_minutes: int | None = None,
) -> str:
    settings = get_settings()
    ttl_minutes = (
        expires_minutes
        if expires_minutes is not None
        else (
            settings.eval_token_expire_minutes
            if is_eval
            else settings.access_token_expire_minutes
        )
    )
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "is_eval": is_eval,
        "scope": "eval" if is_eval else "user",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp"]},
        )
    except InvalidTokenError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid or expired authentication token",
            status_code=401,
        ) from exc

    if not payload.get("sub"):
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token payload",
            status_code=401,
        )
    return payload
