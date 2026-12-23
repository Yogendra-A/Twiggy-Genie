import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User
from app.schemas.auth import (
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)


async def register_user(db: AsyncSession, payload: RegisterRequest) -> tuple[User, str]:
    existing = await db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email already exists",
            status_code=409,
        )

    user = User(
        name=payload.name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        is_eval=False,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        default_budget=payload.default_budget,
        delivery_address=payload.delivery_address,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email already exists",
            status_code=409,
        ) from exc

    await db.refresh(user)
    token = create_access_token(user_id=user.id, is_eval=False)
    return user, token


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> tuple[User, str]:
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password",
            status_code=401,
        )

    token = create_access_token(user_id=user.id, is_eval=user.is_eval)
    return user, token


async def update_user_profile(
    db: AsyncSession, user: User, payload: ProfileUpdateRequest
) -> User:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(user, field, value)

    await db.commit()
    await db.refresh(user)
    return user


async def create_eval_user_and_token(
    db: AsyncSession, payload: EvalTokenRequest
) -> tuple[User, str]:
    eval_id = uuid.uuid4()
    random_secret = secrets.token_urlsafe(32)
    user = User(
        id=eval_id,
        name=f"Eval User {str(eval_id)[:8]}",
        email=f"eval-{eval_id}@eval.twiggygenie.local",
        password_hash=hash_password(random_secret),
        is_eval=True,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        default_budget=payload.budget,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user_id=user.id, is_eval=True)
    return user, token
