from datetime import datetime, timedelta, timezone
import secrets
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.eta import estimate_delivery_eta
from app.core.exceptions import AppError
from app.core.guardrails import (
    check_dish_eligibility,
    compute_cart_hash,
    normalize_allergens,
)
from app.db.models import (
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    Restaurant,
    User,
)
from app.schemas.commerce import (
    CartItemResponse,
    ConfirmHighValueResponse,
    ETAInfo,
    OrderItemSnapshot,
    OrderListResponse,
    OrderResponse,
    OrderStatusEventResponse,
    PreviewOrderResponse,
)
from app.services.cart_service import (
    build_budget_status,
    get_or_create_locked_cart,
    invalidate_active_confirmations,
)

CANCELLABLE_STATES = {"PLACED", "ACCEPTED"}
TERMINAL_STATES = {"DELIVERED", "CANCELLED"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stage_schedule() -> list[tuple[str, int, str]]:
    settings = get_settings()
    return [
        ("PLACED", 0, "Order placed"),
        ("ACCEPTED", settings.order_stage_accepted_seconds, "Restaurant accepted order"),
        ("PREPARING", settings.order_stage_preparing_seconds, "Kitchen is preparing your food"),
        (
            "OUT_FOR_DELIVERY",
            settings.order_stage_out_for_delivery_seconds,
            "Delivery partner is on the way",
        ),
        ("DELIVERED", settings.order_stage_delivered_seconds, "Order delivered"),
    ]


async def _load_and_validate_cart_contents(
    db: AsyncSession, user: User
) -> tuple[Restaurant, list[tuple[CartItem, Dish]], list[CartItemResponse], int]:
    cart = await get_or_create_locked_cart(db, user.id)
    if cart.restaurant_id is None:
        raise AppError(
            code="EMPTY_CART",
            message="Your cart is empty",
            status_code=400,
        )

    rows = (
        await db.execute(
            select(CartItem, Dish)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id.asc())
        )
    ).all()
    if not rows:
        raise AppError(
            code="EMPTY_CART",
            message="Your cart is empty",
            status_code=400,
        )

    restaurant = await db.scalar(
        select(Restaurant).where(Restaurant.id == cart.restaurant_id)
    )
    if restaurant is None:
        raise AppError(
            code="RESTAURANT_NOT_FOUND",
            message="Cart restaurant no longer exists",
            status_code=404,
        )
    if not restaurant.is_open:
        raise AppError(
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant.name}' is currently closed",
            status_code=400,
        )

    item_responses: list[CartItemResponse] = []
    total_amount = 0
    for cart_item, dish in rows:
        if dish.restaurant_id != restaurant.id:
            raise AppError(
                code="CART_INTEGRITY_ERROR",
                message="Cart item does not belong to the cart restaurant",
                status_code=409,
            )

        eligibility = check_dish_eligibility(
            user=user, dish=dish, restaurant=restaurant
        )
        if not eligibility.eligible:
            primary_code = (
                eligibility.violations[0].code
                if eligibility.violations
                else "DIET_OR_ALLERGEN_VIOLATION"
            )
            raise AppError(
                code=primary_code,
                message=f"{dish.name}: {'; '.join(eligibility.reasons)}",
                status_code=422,
                details={
                    "dish_id": dish.id,
                    "reasons": eligibility.reasons,
                    "violations": [
                        {"code": v.code, "message": v.message}
                        for v in eligibility.violations
                    ],
                },
            )

        cart_item.unit_price = dish.price
        line_total = dish.price * cart_item.quantity
        total_amount += line_total
        item_responses.append(
            CartItemResponse(
                id=cart_item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=cart_item.quantity,
                unit_price=dish.price,
                line_total=line_total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens),
                prep_minutes=dish.prep_minutes,
            )
        )

    return restaurant, rows, item_responses, total_amount


async def preview_order(
    db: AsyncSession,
    user: User,
    *,
    delivery_address: str | None = None,
    max_budget: int | None = None,
) -> PreviewOrderResponse:
    settings = get_settings()
    restaurant, rows, item_responses, total_amount = await _load_and_validate_cart_contents(
        db, user
    )

    if max_budget is not None and total_amount > max_budget:
        raise AppError(
            code="EXPLICIT_BUDGET_EXCEEDED",
            message=(
                f"Cart total (₹{total_amount}) exceeds explicit order budget "
                f"limit of ₹{max_budget}."
            ),
            status_code=422,
            details={"total_amount": total_amount, "explicit_max_budget": max_budget},
        )

    if delivery_address and delivery_address.strip():
        resolved_address = delivery_address.strip()
    elif user.delivery_address and user.delivery_address.strip():
        resolved_address = user.delivery_address.strip()
    elif user.is_eval and user.city and user.city.strip():
        resolved_address = f"[EVALUATION SIMULATED ADDRESS] City Center, {user.city.strip()}"
    else:
        raise AppError(
            code="DELIVERY_ADDRESS_REQUIRED",
            message="A delivery address is required to preview and place an order",
            status_code=400,
        )

    eta = estimate_delivery_eta(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.lat,
        user_lng=user.lng,
        user_city=user.city,
        prep_minutes_list=[dish.prep_minutes for _, dish in rows],
        speed_kmph=settings.delivery_speed_kmph,
    )

    cart_hash = compute_cart_hash(
        user_id=user.id,
        restaurant_id=restaurant.id,
        items=[(dish.id, ci.quantity, dish.price) for ci, dish in rows],
    )
    requires_high_value = total_amount > settings.high_value_order_threshold
    challenge_token = secrets.token_urlsafe(24) if requires_high_value else None
    now = _utc_now()
    expires_at = now + timedelta(minutes=settings.confirmation_ttl_minutes)
    token = secrets.token_urlsafe(32)

    await invalidate_active_confirmations(db, user.id)
    confirmation = OrderConfirmation(
        token=token,
        user_id=user.id,
        cart_hash=cart_hash,
        total_amount=total_amount,
        requires_high_value_confirm=requires_high_value,
        high_value_challenge_token=challenge_token,
        high_value_confirmed=False,
        high_value_confirmed_at=None,
        delivery_address=resolved_address,
        user_diet_snapshot=user.diet,
        user_allergens_snapshot=normalize_allergens(
            user.allergens if isinstance(user.allergens, list) else []
        ),
        explicit_max_budget=max_budget,
        expires_at=expires_at,
    )
    db.add(confirmation)
    await db.commit()

    return PreviewOrderResponse(
        confirmation_token=token,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=resolved_address,
        items=item_responses,
        total_amount=total_amount,
        estimated_eta=ETAInfo(
            eta_minutes=eta.eta_minutes,
            prep_minutes=eta.prep_minutes,
            travel_minutes=eta.travel_minutes,
            distance_km=eta.distance_km,
            coordinate_source=eta.coordinate_source,
            methodology=eta.methodology,
        ),
        requires_high_value_confirm=requires_high_value,
        high_value_confirmed=False,
        high_value_challenge_token=challenge_token,
        high_value_threshold=settings.high_value_order_threshold,
        explicit_max_budget=max_budget,
        budget_status=build_budget_status(total_amount, user.default_budget),
        expires_at=expires_at,
    )


async def confirm_high_value_order(
    db: AsyncSession,
    user: User,
    *,
    confirmation_token: str,
    challenge_token: str,
) -> ConfirmHighValueResponse:
    # Enforce consistent lock order: Cart -> OrderConfirmation
    await get_or_create_locked_cart(db, user.id)
    confirmation = await db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token == confirmation_token)
        .with_for_update()
    )
    if confirmation is None:
        raise AppError(
            code="CONFIRMATION_NOT_FOUND",
            message="Order confirmation token is invalid or unknown",
            status_code=404,
        )
    if confirmation.user_id != user.id:
        raise AppError(
            code="CONFIRMATION_FORBIDDEN",
            message="Order confirmation does not belong to the authenticated user",
            status_code=403,
        )
    if confirmation.used_at is not None:
        raise AppError(
            code="CONFIRMATION_ALREADY_USED",
            message="Order confirmation token has already been used",
            status_code=409,
        )
    if confirmation.invalidated_at is not None:
        raise AppError(
            code="CONFIRMATION_INVALIDATED",
            message="Order confirmation was invalidated; please preview again",
            status_code=409,
        )
    now = _utc_now()
    if confirmation.expires_at <= now:
        raise AppError(
            code="CONFIRMATION_EXPIRED",
            message="Order confirmation token has expired; please preview again",
            status_code=410,
        )
    if (
        not confirmation.requires_high_value_confirm
        or not confirmation.high_value_challenge_token
    ):
        raise AppError(
            code="HIGH_VALUE_CHALLENGE_NOT_REQUIRED",
            message="This order does not require a high-value confirmation challenge",
            status_code=400,
        )
    if not secrets.compare_digest(
        challenge_token, confirmation.high_value_challenge_token
    ):
        raise AppError(
            code="INVALID_HIGH_VALUE_CHALLENGE",
            message="High-value confirmation challenge token is invalid",
            status_code=403,
        )

    confirmation.high_value_confirmed = True
    confirmation.high_value_confirmed_at = now
    await db.commit()

    return ConfirmHighValueResponse(
        confirmation_token=confirmation.token,
        high_value_confirmed=True,
        total_amount=confirmation.total_amount,
        expires_at=confirmation.expires_at,
    )


async def place_order(
    db: AsyncSession,
    user: User,
    *,
    confirmation_token: str,
    confirm_high_value: bool = False,
    high_value_challenge_token: str | None = None,
    delivery_address: str | None = None,
) -> OrderResponse:
    settings = get_settings()
    # Enforce consistent lock order across all mutations: Cart -> OrderConfirmation -> Order
    cart = await get_or_create_locked_cart(db, user.id)
    confirmation = await db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token == confirmation_token)
        .with_for_update()
    )
    if confirmation is None:
        raise AppError(
            code="CONFIRMATION_NOT_FOUND",
            message="Order confirmation token is invalid or unknown",
            status_code=404,
        )
    if confirmation.user_id != user.id:
        raise AppError(
            code="CONFIRMATION_FORBIDDEN",
            message="Order confirmation does not belong to the authenticated user",
            status_code=403,
        )
    if confirmation.used_at is not None:
        raise AppError(
            code="CONFIRMATION_ALREADY_USED",
            message="Order confirmation token has already been used",
            status_code=409,
        )
    if confirmation.invalidated_at is not None:
        raise AppError(
            code="CONFIRMATION_INVALIDATED",
            message="Order confirmation was invalidated by a cart change; please preview again",
            status_code=409,
        )
    now = _utc_now()
    if confirmation.expires_at <= now:
        raise AppError(
            code="CONFIRMATION_EXPIRED",
            message="Order confirmation token has expired; please preview again",
            status_code=410,
        )

    if (
        delivery_address is not None
        and delivery_address.strip() != confirmation.delivery_address
    ):
        raise AppError(
            code="DELIVERY_ADDRESS_CHANGED",
            message="Delivery address changed after preview; please preview again",
            status_code=409,
        )

    current_allergens = normalize_allergens(
        user.allergens if isinstance(user.allergens, list) else []
    )
    if (
        user.diet != confirmation.user_diet_snapshot
        or current_allergens != confirmation.user_allergens_snapshot
    ):
        raise AppError(
            code="PROFILE_CHANGED_AFTER_PREVIEW",
            message="Dietary or allergen profile changed after preview; please preview again",
            status_code=422,
        )

    restaurant, rows, _, total_amount = await _load_and_validate_cart_contents(db, user)

    current_hash = compute_cart_hash(
        user_id=user.id,
        restaurant_id=restaurant.id,
        items=[(dish.id, ci.quantity, dish.price) for ci, dish in rows],
    )
    if current_hash != confirmation.cart_hash or total_amount != confirmation.total_amount:
        raise AppError(
            code="CART_MODIFIED",
            message="Cart contents or prices changed after preview; please preview again",
            status_code=409,
        )

    if (
        confirmation.explicit_max_budget is not None
        and total_amount > confirmation.explicit_max_budget
    ):
        raise AppError(
            code="EXPLICIT_BUDGET_EXCEEDED",
            message=(
                f"Order total (₹{total_amount}) exceeds explicit order budget "
                f"limit of ₹{confirmation.explicit_max_budget}."
            ),
            status_code=422,
        )

    if confirmation.requires_high_value_confirm:
        challenge_verified = bool(
            confirmation.high_value_confirmed
            or (
                confirm_high_value
                and high_value_challenge_token
                and confirmation.high_value_challenge_token
                and secrets.compare_digest(
                    high_value_challenge_token,
                    confirmation.high_value_challenge_token,
                )
            )
        )
        if not challenge_verified:
            raise AppError(
                code="HIGH_VALUE_CHALLENGE_REQUIRED",
                message=(
                    f"Orders above ₹{settings.high_value_order_threshold} require completing "
                    "the server-issued high-value confirmation challenge."
                ),
                status_code=400,
                details={
                    "requires_high_value_confirm": True,
                    "high_value_threshold": settings.high_value_order_threshold,
                },
            )
        if not confirmation.high_value_confirmed:
            confirmation.high_value_confirmed = True
            confirmation.high_value_confirmed_at = now

    eta = estimate_delivery_eta(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.lat,
        user_lng=user.lng,
        user_city=user.city,
        prep_minutes_list=[dish.prep_minutes for _, dish in rows],
        speed_kmph=settings.delivery_speed_kmph,
    )

    confirmation.used_at = now

    order = Order(
        order_code=f"TG-{secrets.token_hex(4).upper()}",
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total_amount=total_amount,
        delivery_address=confirmation.delivery_address,
        eta_minutes=eta.eta_minutes,
        confirmation_id=confirmation.id,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    await db.flush()

    for cart_item, dish in rows:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=cart_item.quantity,
                unit_price=dish.price,
            )
        )

    db.add(
        OrderStatusEvent(
            order_id=order.id,
            status="PLACED",
            note="Order placed",
            created_at=now,
        )
    )

    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.updated_at = now

    await db.commit()
    return await _build_order_response(db, order)


async def _sync_order_progression(db: AsyncSession, order: Order) -> None:
    if order.status in TERMINAL_STATES:
        return

    now = _utc_now()
    elapsed = max(0.0, (now - order.created_at).total_seconds())

    existing_events = (
        await db.scalars(
            select(OrderStatusEvent)
            .where(OrderStatusEvent.order_id == order.id)
            .order_by(OrderStatusEvent.created_at.asc())
        )
    ).all()
    seen_statuses = {event.status for event in existing_events}
    last_event_time = (
        existing_events[-1].created_at if existing_events else order.created_at
    )

    changed = False
    for stage, threshold_seconds, note in _stage_schedule():
        if elapsed >= threshold_seconds and stage not in seen_statuses:
            candidate_time = order.created_at + timedelta(seconds=threshold_seconds)
            event_time = max(
                candidate_time, last_event_time + timedelta(microseconds=1)
            )
            db.add(
                OrderStatusEvent(
                    order_id=order.id,
                    status=stage,
                    note=note,
                    created_at=event_time,
                )
            )
            order.status = stage
            order.updated_at = now
            seen_statuses.add(stage)
            last_event_time = event_time
            changed = True

    if changed:
        await db.commit()


async def _build_order_response(db: AsyncSession, order: Order) -> OrderResponse:
    restaurant = await db.scalar(
        select(Restaurant).where(Restaurant.id == order.restaurant_id)
    )
    items = (
        await db.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.dish_id.asc())
        )
    ).all()
    events = (
        await db.scalars(
            select(OrderStatusEvent)
            .where(OrderStatusEvent.order_id == order.id)
            .order_by(OrderStatusEvent.created_at.asc())
        )
    ).all()

    return OrderResponse(
        id=order.id,
        order_code=order.order_code,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else order.restaurant_id,
        status=order.status,
        total_amount=order.total_amount,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[
            OrderItemSnapshot(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.unit_price * item.quantity,
            )
            for item in items
        ],
        status_events=[
            OrderStatusEventResponse(
                status=event.status,
                note=event.note,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


async def _get_locked_user_order(
    db: AsyncSession, user: User, order_id: UUID
) -> Order:
    order = await db.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if order is None:
        raise AppError(
            code="ORDER_NOT_FOUND",
            message="Order not found",
            status_code=404,
        )
    if order.user_id != user.id:
        raise AppError(
            code="ORDER_FORBIDDEN",
            message="You do not have access to this order",
            status_code=403,
        )
    return order


async def track_order(
    db: AsyncSession, user: User, *, order_id: UUID
) -> OrderResponse:
    order = await _get_locked_user_order(db, user, order_id)
    await _sync_order_progression(db, order)
    return await _build_order_response(db, order)


async def list_orders(db: AsyncSession, user: User) -> OrderListResponse:
    orders = (
        await db.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc())
            .with_for_update()
        )
    ).all()

    items: list[OrderResponse] = []
    for order in orders:
        await _sync_order_progression(db, order)
        items.append(await _build_order_response(db, order))
    return OrderListResponse(items=items)


async def cancel_order(
    db: AsyncSession,
    user: User,
    *,
    order_id: UUID,
    reason: str | None = None,
) -> OrderResponse:
    order = await _get_locked_user_order(db, user, order_id)
    await _sync_order_progression(db, order)

    if order.status not in CANCELLABLE_STATES:
        raise AppError(
            code="ORDER_NOT_CANCELLABLE",
            message=f"Order cannot be cancelled once in '{order.status}' status",
            status_code=409,
        )

    now = _utc_now()
    order.status = "CANCELLED"
    order.updated_at = now
    db.add(
        OrderStatusEvent(
            order_id=order.id,
            status="CANCELLED",
            note=reason.strip() if reason and reason.strip() else "Cancelled by user",
            created_at=now,
        )
    )
    await db.commit()
    return await _build_order_response(db, order)
