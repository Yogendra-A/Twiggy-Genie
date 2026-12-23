from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Missing or invalid bearer token",
            status_code=401,
        )

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token subject",
            status_code=401,
        ) from exc

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Authenticated user not found",
            status_code=401,
        )
    return user
