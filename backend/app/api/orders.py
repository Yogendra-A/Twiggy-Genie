import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
import json
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.config import get_settings
from app.db.models import User
from app.db.session import AsyncSessionLocal, get_db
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


def _sse_order_frame(event_type: str, data: dict, event_id: str | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id else ""
    return f"{prefix}event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"


@router.get("/{order_id}/events")
async def stream_order_events(
    order_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    initial_order = await track_order(db, current_user, order_id=order_id)
    settings = get_settings()
    thresholds = [
        settings.order_stage_accepted_seconds,
        settings.order_stage_preparing_seconds,
        settings.order_stage_out_for_delivery_seconds,
        settings.order_stage_delivered_seconds,
    ]

    async def _event_stream() -> AsyncIterator[str]:
        last_seen_count = len(initial_order.status_events)
        current_status = initial_order.status
        yield _sse_order_frame(
            "order_snapshot",
            initial_order.model_dump(mode="json"),
            event_id=f"{initial_order.id}:{current_status}",
        )

        if current_status in ("DELIVERED", "CANCELLED"):
            yield _sse_order_frame("done", {"status": current_status})
            return

        while True:
            if await request.is_disconnected():
                break

            elapsed = (datetime.now(timezone.utc) - initial_order.created_at).total_seconds()
            next_waits = [t - elapsed for t in thresholds if t > elapsed]
            sleep_for = min(1.0, max(0.2, min(next_waits))) if next_waits else 0.5
            await asyncio.sleep(sleep_for)

            if await request.is_disconnected():
                break

            async with AsyncSessionLocal() as poll_db:
                user_row = await poll_db.get(User, current_user.id)
                if user_row is None:
                    break
                updated = await track_order(poll_db, user_row, order_id=order_id)

            if len(updated.status_events) > last_seen_count:
                for ev in updated.status_events[last_seen_count:]:
                    yield _sse_order_frame(
                        "order_status",
                        {
                            "order_id": str(updated.id),
                            "status": ev.status,
                            "note": ev.note,
                            "created_at": ev.created_at.isoformat(),
                            "order": updated.model_dump(mode="json"),
                        },
                        event_id=f"{updated.id}:{ev.status}",
                    )
                last_seen_count = len(updated.status_events)

            current_status = updated.status
            if current_status in ("DELIVERED", "CANCELLED"):
                yield _sse_order_frame("done", {"status": current_status})
                break

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
