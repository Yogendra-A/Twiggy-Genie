from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.guardrails import check_dish_eligibility
from app.db.models import (
    CartItem,
    Dish,
    GroupOrder,
    GroupOrderInvite,
    GroupOrderItem,
    GroupOrderMember,
    Restaurant,
    User,
)
from app.services.cart_service import (
    get_or_create_locked_cart,
    invalidate_active_confirmations,
)
from app.services.order_service import place_order, preview_order

GROUP_MUTABLE_STATUSES = {"OPEN", "CHECKOUT_PENDING"}
GROUP_TERMINAL_STATUSES = {"ORDERED", "CLOSED", "EXPIRED"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_invite_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def _sync_group_expiration(db: AsyncSession, group: GroupOrder) -> None:
    if group.status in GROUP_MUTABLE_STATUSES and group.expires_at <= _utc_now():
        group.status = "EXPIRED"
        await db.commit()


async def _require_membership(
    db: AsyncSession, group_id: UUID, user_id: UUID
) -> tuple[GroupOrder, GroupOrderMember]:
    group = await db.get(GroupOrder, group_id)
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    await _sync_group_expiration(db, group)
    member = await db.scalar(
        select(GroupOrderMember).where(
            GroupOrderMember.group_order_id == group_id,
            GroupOrderMember.user_id == user_id,
        )
    )
    if member is None:
        raise AppError(
            status_code=403,
            code="GROUP_ACCESS_DENIED",
            message="You are not a member of this group order.",
        )
    return group, member


async def build_group_detail(
    db: AsyncSession, group_id: UUID, viewer: User
) -> dict[str, Any]:
    group, viewer_member = await _require_membership(db, group_id, viewer.id)
    restaurant = await db.get(Restaurant, group.restaurant_id)

    members = (
        await db.scalars(
            select(GroupOrderMember)
            .where(GroupOrderMember.group_order_id == group.id)
            .order_by(GroupOrderMember.joined_at.asc())
        )
    ).all()

    rows = (
        await db.execute(
            select(GroupOrderItem, Dish, GroupOrderMember)
            .join(Dish, Dish.id == GroupOrderItem.dish_id)
            .join(GroupOrderMember, GroupOrderMember.id == GroupOrderItem.member_id)
            .where(GroupOrderItem.group_order_id == group.id)
            .order_by(GroupOrderItem.created_at.asc())
        )
    ).all()

    member_totals: dict[UUID, int] = {m.id: 0 for m in members}
    items_out: list[dict[str, Any]] = []
    subtotal = 0
    for item, dish, owner in rows:
        line_total = item.unit_price_snapshot * item.quantity
        subtotal += line_total
        member_totals[owner.id] = member_totals.get(owner.id, 0) + line_total
        items_out.append(
            {
                "id": str(item.id),
                "dish_id": dish.id,
                "dish_name": dish.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price_snapshot,
                "line_total": line_total,
                "member_id": str(owner.id),
                "member_name": owner.display_name,
                "is_mine": item.user_id == viewer.id,
            }
        )

    members_out = [
        {
            "id": str(m.id),
            "display_name": m.display_name,
            "role": m.role,
            "diet": m.diet_snapshot,
            "allergens": m.allergens_snapshot or [],
            "contribution_amount": member_totals.get(m.id, 0),
            "is_me": m.user_id == viewer.id,
        }
        for m in members
    ]

    budget_exceeded = (
        group.group_budget is not None and subtotal > group.group_budget
    )

    active_invite_count = 0
    if viewer_member.role == "host":
        now = _utc_now()
        invites = (
            await db.scalars(
                select(GroupOrderInvite).where(
                    GroupOrderInvite.group_order_id == group.id,
                    GroupOrderInvite.revoked_at.is_(None),
                    GroupOrderInvite.expires_at > now,
                )
            )
        ).all()
        active_invite_count = len(invites)

    return {
        "id": str(group.id),
        "name": group.name,
        "status": group.status,
        "version": group.version,
        "is_host": viewer_member.role == "host",
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
        }
        if restaurant
        else None,
        "group_budget": group.group_budget,
        "subtotal": subtotal,
        "budget_exceeded": budget_exceeded,
        "order_id": str(group.order_id) if group.order_id else None,
        "expires_at": group.expires_at.isoformat(),
        "compatibility_note": (
            "Conservative group safety: every item must satisfy both your dietary/allergen "
            "profile and the host's mandatory checkout restrictions."
        ),
        "active_invite_count": active_invite_count,
        "members": members_out,
        "items": items_out,
    }


async def list_user_groups(db: AsyncSession, user: User) -> list[dict[str, Any]]:
    memberships = (
        await db.scalars(
            select(GroupOrderMember)
            .where(GroupOrderMember.user_id == user.id)
            .order_by(GroupOrderMember.joined_at.desc())
        )
    ).all()
    results: list[dict[str, Any]] = []
    for m in memberships:
        detail = await build_group_detail(db, m.group_order_id, user)
        results.append(detail)
    return results


async def create_group_order(
    db: AsyncSession,
    host: User,
    *,
    restaurant_id: str,
    name: str | None = None,
    group_budget: int | None = None,
    expires_in_minutes: int = 120,
) -> dict[str, Any]:
    restaurant = await db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError(
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant {restaurant_id} not found.",
        )
    if not restaurant.is_open:
        raise AppError(
            status_code=400,
            code="RESTAURANT_CLOSED",
            message=f"{restaurant.name} is currently closed.",
        )

    now = _utc_now()
    expires_at = now + timedelta(minutes=expires_in_minutes)
    group = GroupOrder(
        host_user_id=host.id,
        restaurant_id=restaurant.id,
        name=(name or f"{restaurant.name} Group").strip()[:120],
        status="OPEN",
        group_budget=group_budget,
        version=1,
        expires_at=expires_at,
    )
    db.add(group)
    await db.flush()

    host_member = GroupOrderMember(
        group_order_id=group.id,
        user_id=host.id,
        role="host",
        display_name=host.name,
        diet_snapshot=host.diet,
        allergens_snapshot=list(host.allergens or []),
    )
    db.add(host_member)

    raw_token = secrets.token_urlsafe(32)
    invite = GroupOrderInvite(
        group_order_id=group.id,
        token_hash=_hash_invite_token(raw_token),
        created_by_user_id=host.id,
        expires_at=expires_at,
    )
    db.add(invite)
    await db.commit()

    detail = await build_group_detail(db, group.id, host)
    return {"group": detail, "invite_token": raw_token}


async def generate_group_invite(
    db: AsyncSession,
    group_id: UUID,
    host: User,
    *,
    expires_in_minutes: int = 120,
) -> dict[str, Any]:
    group, member = await _require_membership(db, group_id, host.id)
    if member.role != "host":
        raise AppError(
            status_code=403,
            code="HOST_ONLY_ACTION",
            message="Only the group host can generate invitations.",
        )
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"Cannot create invite while group is {group.status}.",
        )
    raw_token = secrets.token_urlsafe(32)
    exp = min(group.expires_at, _utc_now() + timedelta(minutes=expires_in_minutes))
    invite = GroupOrderInvite(
        group_order_id=group.id,
        token_hash=_hash_invite_token(raw_token),
        created_by_user_id=host.id,
        expires_at=exp,
    )
    db.add(invite)
    await db.commit()
    return {"invite_token": raw_token, "expires_at": exp.isoformat()}


async def revoke_group_invites(
    db: AsyncSession, group_id: UUID, host: User
) -> dict[str, Any]:
    group, member = await _require_membership(db, group_id, host.id)
    if member.role != "host":
        raise AppError(
            status_code=403,
            code="HOST_ONLY_ACTION",
            message="Only the group host can revoke invitations.",
        )
    now = _utc_now()
    invites = (
        await db.scalars(
            select(GroupOrderInvite).where(
                GroupOrderInvite.group_order_id == group.id,
                GroupOrderInvite.revoked_at.is_(None),
            )
        )
    ).all()
    for inv in invites:
        inv.revoked_at = now
    await db.commit()
    return {"revoked_count": len(invites)}


async def join_group_by_invite(
    db: AsyncSession, user: User, invite_token: str
) -> dict[str, Any]:
    token_hash = _hash_invite_token(invite_token.strip())
    invite = await db.scalar(
        select(GroupOrderInvite).where(GroupOrderInvite.token_hash == token_hash)
    )
    if invite is None:
        raise AppError(
            status_code=404,
            code="INVALID_GROUP_INVITE",
            message="Invitation link is invalid.",
        )
    now = _utc_now()
    if invite.revoked_at is not None:
        raise AppError(
            status_code=400,
            code="INVITE_REVOKED",
            message="This invitation link has been revoked by the host.",
        )
    if invite.expires_at <= now:
        raise AppError(
            status_code=400,
            code="INVITE_EXPIRED",
            message="This invitation link has expired.",
        )

    group = await db.scalar(
        select(GroupOrder)
        .where(GroupOrder.id == invite.group_order_id)
        .with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    await _sync_group_expiration(db, group)
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"This group order is {group.status} and no longer accepting members.",
        )

    existing = await db.scalar(
        select(GroupOrderMember).where(
            GroupOrderMember.group_order_id == group.id,
            GroupOrderMember.user_id == user.id,
        )
    )
    if existing is None:
        db.add(
            GroupOrderMember(
                group_order_id=group.id,
                user_id=user.id,
                role="participant",
                display_name=user.name,
                diet_snapshot=user.diet,
                allergens_snapshot=list(user.allergens or []),
            )
        )
        group.version += 1
        await db.commit()
    return await build_group_detail(db, group.id, user)


async def close_group_order(
    db: AsyncSession, group_id: UUID, host: User
) -> dict[str, Any]:
    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    if group.host_user_id != host.id:
        raise AppError(
            status_code=403,
            code="HOST_ONLY_ACTION",
            message="Only the group host can close the group order.",
        )
    if group.status == "ORDERED":
        raise AppError(
            status_code=400,
            code="GROUP_ALREADY_ORDERED",
            message="Cannot close a group that has already been ordered.",
        )
    group.status = "CLOSED"
    group.version += 1
    await db.commit()
    return await build_group_detail(db, group.id, host)


async def add_group_item(
    db: AsyncSession,
    group_id: UUID,
    user: User,
    *,
    dish_id: str,
    quantity: int,
) -> dict[str, Any]:
    if quantity <= 0 or quantity > 20:
        raise AppError(
            status_code=400,
            code="INVALID_QUANTITY",
            message="Quantity must be between 1 and 20.",
        )

    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    await _sync_group_expiration(db, group)
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"Group order is {group.status} and cannot be modified.",
        )

    member = await db.scalar(
        select(GroupOrderMember).where(
            GroupOrderMember.group_order_id == group.id,
            GroupOrderMember.user_id == user.id,
        )
    )
    if member is None:
        raise AppError(
            status_code=403,
            code="GROUP_ACCESS_DENIED",
            message="You must join the group before adding items.",
        )

    dish = await db.get(Dish, dish_id)
    if dish is None:
        raise AppError(status_code=404, code="DISH_NOT_FOUND", message="Dish not found.")
    if dish.restaurant_id != group.restaurant_id:
        raise AppError(
            status_code=400,
            code="MIXED_RESTAURANT_NOT_ALLOWED",
            message="All group items must belong to the group's selected restaurant.",
        )

    restaurant = await db.get(Restaurant, group.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=400,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed.",
        )

    # Validate against participant's own restrictions
    elig_user = check_dish_eligibility(dish=dish, user=user)
    if not elig_user.eligible:
        code = elig_user.violations[0].code if elig_user.violations else "RESTRICTION_VIOLATION"
        msg = elig_user.reasons[0] if elig_user.reasons else "Dish violates your dietary/allergen profile."
        raise AppError(status_code=400, code=code, message=msg)

    # Conservative group safety: also validate against host's mandatory checkout restrictions
    host_user = await db.get(User, group.host_user_id)
    if host_user is not None and host_user.id != user.id:
        elig_host = check_dish_eligibility(dish=dish, user=host_user)
        if not elig_host.eligible:
            code = elig_host.violations[0].code if elig_host.violations else "HOST_RESTRICTION_VIOLATION"
            reason = elig_host.reasons[0] if elig_host.reasons else "Dish conflicts with host restrictions."
            raise AppError(
                status_code=400,
                code=code,
                message=f"Group compatibility check failed: {reason}",
            )

    existing = await db.scalar(
        select(GroupOrderItem).where(
            GroupOrderItem.group_order_id == group.id,
            GroupOrderItem.user_id == user.id,
            GroupOrderItem.dish_id == dish.id,
        )
    )
    if existing is None:
        db.add(
            GroupOrderItem(
                group_order_id=group.id,
                member_id=member.id,
                user_id=user.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price_snapshot=dish.price,
            )
        )
    else:
        new_qty = existing.quantity + quantity
        if new_qty > 20:
            raise AppError(
                status_code=400,
                code="INVALID_QUANTITY",
                message="Total quantity for a single dish cannot exceed 20.",
            )
        existing.quantity = new_qty
        existing.unit_price_snapshot = dish.price

    # Any cart edit invalidates pending checkout snapshots
    if group.status == "CHECKOUT_PENDING":
        group.status = "OPEN"
    group.version += 1
    await db.commit()
    return await build_group_detail(db, group.id, user)


async def update_group_item(
    db: AsyncSession,
    group_id: UUID,
    item_id: UUID,
    user: User,
    *,
    quantity: int,
) -> dict[str, Any]:
    if quantity <= 0 or quantity > 20:
        raise AppError(
            status_code=400,
            code="INVALID_QUANTITY",
            message="Quantity must be between 1 and 20.",
        )

    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    await _sync_group_expiration(db, group)
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"Group order is {group.status} and cannot be modified.",
        )

    item = await db.get(GroupOrderItem, item_id)
    if item is None or item.group_order_id != group.id:
        raise AppError(status_code=404, code="GROUP_ITEM_NOT_FOUND", message="Group item not found.")
    if item.user_id != user.id:
        raise AppError(
            status_code=403,
            code="ITEM_OWNERSHIP_REQUIRED",
            message="You can only modify your own items in the group cart.",
        )

    item.quantity = quantity
    if group.status == "CHECKOUT_PENDING":
        group.status = "OPEN"
    group.version += 1
    await db.commit()
    return await build_group_detail(db, group.id, user)


async def remove_group_item(
    db: AsyncSession,
    group_id: UUID,
    item_id: UUID,
    user: User,
) -> dict[str, Any]:
    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    await _sync_group_expiration(db, group)
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"Group order is {group.status} and cannot be modified.",
        )

    item = await db.get(GroupOrderItem, item_id)
    if item is None or item.group_order_id != group.id:
        raise AppError(status_code=404, code="GROUP_ITEM_NOT_FOUND", message="Group item not found.")
    if item.user_id != user.id:
        raise AppError(
            status_code=403,
            code="ITEM_OWNERSHIP_REQUIRED",
            message="You can only remove your own items from the group cart.",
        )

    await db.delete(item)
    if group.status == "CHECKOUT_PENDING":
        group.status = "OPEN"
    group.version += 1
    await db.commit()
    return await build_group_detail(db, group.id, user)


async def preview_group_checkout(
    db: AsyncSession,
    group_id: UUID,
    host: User,
    *,
    replace_personal_cart: bool = False,
    delivery_address: str | None = None,
    max_budget: int | None = None,
) -> dict[str, Any]:
    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    if group.host_user_id != host.id:
        raise AppError(
            status_code=403,
            code="HOST_ONLY_ACTION",
            message="Only the group host can initiate group checkout.",
        )
    await _sync_group_expiration(db, group)
    if group.status not in GROUP_MUTABLE_STATUSES:
        raise AppError(
            status_code=400,
            code="GROUP_NOT_OPEN",
            message=f"Group order is {group.status} and cannot be checked out.",
        )

    rows = (
        await db.execute(
            select(GroupOrderItem, Dish, User)
            .join(Dish, Dish.id == GroupOrderItem.dish_id)
            .join(User, User.id == GroupOrderItem.user_id)
            .where(GroupOrderItem.group_order_id == group.id)
        )
    ).all()
    if not rows:
        raise AppError(
            status_code=400,
            code="EMPTY_GROUP_CART",
            message="Add at least one item before checking out the group order.",
        )

    restaurant = await db.get(Restaurant, group.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=400,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed.",
        )

    # Revalidate every item against both its owner and the host
    aggregated_dishes: dict[str, tuple[Dish, int]] = {}
    for item, dish, owner in rows:
        elig_owner = check_dish_eligibility(dish=dish, user=owner)
        if not elig_owner.eligible:
            code = elig_owner.violations[0].code if elig_owner.violations else "RESTRICTION_VIOLATION"
            reason = elig_owner.reasons[0] if elig_owner.reasons else "Policy violation"
            raise AppError(
                status_code=400,
                code=code,
                message=f"Group item {dish.name} violates {owner.name}'s profile: {reason}",
            )
        elig_host = check_dish_eligibility(dish=dish, user=host)
        if not elig_host.eligible:
            code = elig_host.violations[0].code if elig_host.violations else "HOST_RESTRICTION_VIOLATION"
            reason = elig_host.reasons[0] if elig_host.reasons else "Policy violation"
            raise AppError(
                status_code=400,
                code=code,
                message=f"Group item {dish.name} violates host restrictions: {reason}",
            )
        prev_dish, prev_qty = aggregated_dishes.get(dish.id, (dish, 0))
        aggregated_dishes[dish.id] = (prev_dish, prev_qty + item.quantity)

    # Protect host's existing personal cart unless explicitly approved
    personal_cart = await get_or_create_locked_cart(db, host.id)
    existing_personal_items = (
        await db.scalars(
            select(CartItem).where(CartItem.cart_id == personal_cart.id)
        )
    ).all()
    if existing_personal_items and not replace_personal_cart:
        raise AppError(
            status_code=409,
            code="PERSONAL_CART_CONFLICT",
            message=(
                "Your personal cart already has items. Confirm replace_personal_cart=true "
                "to replace it with the group cart for checkout."
            ),
        )

    await db.execute(delete(CartItem).where(CartItem.cart_id == personal_cart.id))
    await invalidate_active_confirmations(db, host.id)
    personal_cart.restaurant_id = group.restaurant_id
    for dish_id, (dish, total_qty) in aggregated_dishes.items():
        db.add(
            CartItem(
                cart_id=personal_cart.id,
                dish_id=dish_id,
                quantity=total_qty,
                unit_price=dish.price,
            )
        )
    await db.flush()

    effective_budget = max_budget if max_budget is not None else group.group_budget
    preview = await preview_order(
        db,
        host,
        delivery_address=delivery_address,
        max_budget=effective_budget,
    )

    group.status = "CHECKOUT_PENDING"
    await db.commit()
    return {
        "group_id": str(group.id),
        "group_version": group.version,
        "preview": preview.model_dump(mode="json"),
    }


async def place_group_checkout(
    db: AsyncSession,
    group_id: UUID,
    host: User,
    *,
    expected_version: int,
    confirmation_id: str,
    confirm_high_value: bool = False,
    high_value_challenge_token: str | None = None,
    delivery_address: str | None = None,
) -> dict[str, Any]:
    group = await db.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group order not found.")
    if group.host_user_id != host.id:
        raise AppError(
            status_code=403,
            code="HOST_ONLY_ACTION",
            message="Only the group host can place the group order.",
        )
    await _sync_group_expiration(db, group)
    if group.status == "ORDERED":
        raise AppError(
            status_code=409,
            code="GROUP_ALREADY_ORDERED",
            message="This group order has already been placed.",
        )
    if group.status != "CHECKOUT_PENDING":
        raise AppError(
            status_code=400,
            code="GROUP_CHECKOUT_NOT_PREVIEWED",
            message="Preview the group checkout before placing the order.",
        )
    if group.version != expected_version:
        raise AppError(
            status_code=409,
            code="GROUP_CART_STALE",
            message="The group cart changed after preview. Please preview again before placing.",
        )

    order = await place_order(
        db,
        host,
        confirmation_token=confirmation_id,
        confirm_high_value=confirm_high_value,
        high_value_challenge_token=high_value_challenge_token,
        delivery_address=delivery_address,
    )

    group.status = "ORDERED"
    group.order_id = order.id
    group.version += 1
    await db.commit()

    return {
        "group_id": str(group.id),
        "group_status": group.status,
        "order": order.model_dump(mode="json"),
    }
