from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.commerce import (
    CancelOrderRequest,
    ConfirmHighValueRequest,
    ConfirmHighValueResponse,
    OrderListResponse,
    OrderResponse,
    PlaceOrderRequest,
    PreviewOrderRequest,
    PreviewOrderResponse,
)
from app.services.order_service import (
    cancel_order,
    confirm_high_value_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("/preview", response_model=PreviewOrderResponse)
async def preview_user_order(
    payload: PreviewOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreviewOrderResponse:
    return await preview_order(
        db,
        current_user,
        delivery_address=payload.delivery_address if payload else None,
        max_budget=payload.max_budget if payload else None,
    )


@router.post("/confirm-high-value", response_model=ConfirmHighValueResponse)
async def confirm_high_value(
    payload: ConfirmHighValueRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConfirmHighValueResponse:
    return await confirm_high_value_order(
        db,
        current_user,
        confirmation_token=payload.confirmation_token,
        challenge_token=payload.challenge_token,
    )


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_user_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return await place_order(
        db,
        current_user,
        confirmation_token=payload.confirmation_token,
        confirm_high_value=payload.confirm_high_value,
        high_value_challenge_token=payload.high_value_challenge_token,
        delivery_address=payload.delivery_address,
    )


@router.get("", response_model=OrderListResponse)
async def get_user_orders(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderListResponse:
    return await list_orders(db, current_user)


@router.get("/{order_id}", response_model=OrderResponse)
async def get_user_order(
    order_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return await track_order(db, current_user, order_id=order_id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_user_order(
    order_id: UUID,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return await cancel_order(
        db,
        current_user,
        order_id=order_id,
        reason=payload.reason if payload else None,
    )
