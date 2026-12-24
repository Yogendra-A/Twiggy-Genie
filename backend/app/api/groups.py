import asyncio
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import AsyncSessionLocal, get_db
from app.services.group_service import (
    GROUP_TERMINAL_STATUSES,
    add_group_item,
    build_group_detail,
    close_group_order,
    create_group_order,
    generate_group_invite,
    join_group_by_invite,
    list_user_groups,
    place_group_checkout,
    preview_group_checkout,
    remove_group_item,
    revoke_group_invites,
    update_group_item,
)

router = APIRouter(prefix="/groups", tags=["groups"])


class CreateGroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(min_length=1, max_length=16)
    name: str | None = Field(default=None, max_length=120)
    group_budget: int | None = Field(default=None, gt=0)
    expires_in_minutes: int = Field(default=120, ge=10, le=1440)


class JoinGroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invite_token: str = Field(min_length=8, max_length=256)


class GroupItemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=20)


class GroupItemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=20)


class GroupCheckoutPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replace_personal_cart: bool = False
    delivery_address: str | None = Field(default=None, max_length=500)
    max_budget: int | None = Field(default=None, gt=0)


class GroupCheckoutPlaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    confirmation_id: str = Field(min_length=8, max_length=256)
    confirm_high_value: bool = False
    high_value_challenge_token: str | None = None
    delivery_address: str | None = Field(default=None, max_length=500)


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"


@router.get("")
async def get_my_groups(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return {"items": await list_user_groups(db, current_user)}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: CreateGroupRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await create_group_order(
        db,
        current_user,
        restaurant_id=payload.restaurant_id,
        name=payload.name,
        group_budget=payload.group_budget,
        expires_in_minutes=payload.expires_in_minutes,
    )


@router.post("/join")
async def join_group(
    payload: JoinGroupRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await join_group_by_invite(db, current_user, payload.invite_token)


@router.get("/{group_id}")
async def get_group(
    group_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await build_group_detail(db, group_id, current_user)


@router.post("/{group_id}/invites")
async def create_invite(
    group_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await generate_group_invite(db, group_id, current_user)


@router.post("/{group_id}/invites/revoke")
async def revoke_invites(
    group_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await revoke_group_invites(db, group_id, current_user)


@router.post("/{group_id}/close")
async def close_group(
    group_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await close_group_order(db, group_id, current_user)


@router.post("/{group_id}/items")
async def add_item(
    group_id: UUID,
    payload: GroupItemCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await add_group_item(
        db,
        group_id,
        current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
    )


@router.patch("/{group_id}/items/{item_id}")
async def patch_item(
    group_id: UUID,
    item_id: UUID,
    payload: GroupItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await update_group_item(
        db,
        group_id,
        item_id,
        current_user,
        quantity=payload.quantity,
    )


@router.delete("/{group_id}/items/{item_id}")
async def delete_item(
    group_id: UUID,
    item_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await remove_group_item(db, group_id, item_id, current_user)


@router.post("/{group_id}/checkout/preview")
async def preview_checkout(
    group_id: UUID,
    payload: GroupCheckoutPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await preview_group_checkout(
        db,
        group_id,
        current_user,
        replace_personal_cart=payload.replace_personal_cart,
        delivery_address=payload.delivery_address,
        max_budget=payload.max_budget,
    )


@router.post("/{group_id}/checkout/place")
async def place_checkout(
    group_id: UUID,
    payload: GroupCheckoutPlaceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await place_group_checkout(
        db,
        group_id,
        current_user,
        expected_version=payload.expected_version,
        confirmation_id=payload.confirmation_id,
        confirm_high_value=payload.confirm_high_value,
        high_value_challenge_token=payload.high_value_challenge_token,
        delivery_address=payload.delivery_address,
    )


@router.get("/{group_id}/events")
async def stream_group_events(
    group_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    initial = await build_group_detail(db, group_id, current_user)

    async def event_generator():
        last_version = initial["version"]
        last_status = initial["status"]
        yield _format_sse("group_snapshot", initial)

        if last_status in GROUP_TERMINAL_STATUSES:
            yield _format_sse("done", {"status": last_status})
            return

        try:
            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(1.0)
                if await request.is_disconnected():
                    break

                async with AsyncSessionLocal() as poll_db:
                    current = await build_group_detail(poll_db, group_id, current_user)
                if (
                    current["version"] != last_version
                    or current["status"] != last_status
                ):
                    last_version = current["version"]
                    last_status = current["status"]
                    yield _format_sse("group_updated", current)

                if last_status in GROUP_TERMINAL_STATUSES:
                    yield _format_sse("done", {"status": last_status})
                    break
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
