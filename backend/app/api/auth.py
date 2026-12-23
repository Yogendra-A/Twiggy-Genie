from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.config import get_settings
from app.core.rate_limit import eval_rate_limiter
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.services.auth_service import (
    authenticate_user,
    create_eval_user_and_token,
    register_user,
    update_user_profile,
)

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    user, token = await register_user(db, payload)
    return AuthResponse(
        access_token=token,
        user=ProfileResponse.model_validate(user),
    )


@router.post("/auth/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    user, token = await authenticate_user(db, payload)
    return AuthResponse(
        access_token=token,
        user=ProfileResponse.model_validate(user),
    )


@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
) -> ProfileResponse:
    return ProfileResponse.model_validate(current_user)


@router.patch("/profile", response_model=ProfileResponse)
async def patch_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProfileResponse:
    updated = await update_user_profile(db, current_user, payload)
    return ProfileResponse.model_validate(updated)


@router.post("/eval/token", response_model=EvalTokenResponse)
async def create_eval_token(
    payload: EvalTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> EvalTokenResponse:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    eval_rate_limiter.check(
        key=client_ip,
        max_requests=settings.eval_rate_limit_max_requests,
        window_seconds=settings.eval_rate_limit_window_seconds,
    )
    _, token = await create_eval_user_and_token(db, payload)
    return EvalTokenResponse(token=token)
