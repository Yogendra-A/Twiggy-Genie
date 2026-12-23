from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.guardrails import check_dish_eligibility
from app.db.models import Cart, CartItem, Dish, OrderConfirmation, Restaurant, User
from app.schemas.commerce import BudgetStatus, CartItemResponse, CartResponse


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_budget_status(subtotal: int, default_budget: int | None) -> BudgetStatus:
    if default_budget is None:
        return BudgetStatus(
            default_budget=None,
            is_over_budget=False,
            remaining_budget=None,
            warning=None,
        )
    remaining = default_budget - subtotal
    is_over = subtotal > default_budget
    warning = (
        f"Cart total (₹{subtotal}) exceeds your budget of ₹{default_budget} by ₹{subtotal - default_budget}."
        if is_over
        else None
    )
    return BudgetStatus(
        default_budget=default_budget,
        is_over_budget=is_over,
        remaining_budget=remaining,
        warning=warning,
    )


async def invalidate_active_confirmations(db: AsyncSession, user_id: UUID) -> None:
    await db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=_utc_now())
    )


async def get_or_create_locked_cart(db: AsyncSession, user_id: UUID) -> Cart:
    cart = await db.scalar(
        select(Cart).where(Cart.user_id == user_id).with_for_update()
    )
    if cart is not None:
        return cart

    await db.execute(
        pg_insert(Cart)
        .values(user_id=user_id, restaurant_id=None, updated_at=_utc_now())
        .on_conflict_do_nothing(index_elements=["user_id"])
    )
    cart = await db.scalar(
        select(Cart).where(Cart.user_id == user_id).with_for_update()
    )
    assert cart is not None
    return cart


async def _build_cart_response(db: AsyncSession, user: User) -> CartResponse:
    cart = await db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None or cart.restaurant_id is None:
        return CartResponse(
            cart_id=cart.id if cart else None,
            restaurant_id=None,
            restaurant_name=None,
            restaurant_is_open=None,
            items=[],
            item_count=0,
            subtotal=0,
            budget_status=build_budget_status(0, user.default_budget),
        )

    restaurant = await db.scalar(
        select(Restaurant).where(Restaurant.id == cart.restaurant_id)
    )
    rows = (
        await db.execute(
            select(CartItem, Dish)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id.asc())
        )
    ).all()

    items: list[CartItemResponse] = []
    subtotal = 0
    item_count = 0
    for cart_item, dish in rows:
        line_total = dish.price * cart_item.quantity
        subtotal += line_total
        item_count += cart_item.quantity
        items.append(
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

    return CartResponse(
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        items=items,
        item_count=item_count,
        subtotal=subtotal,
        budget_status=build_budget_status(subtotal, user.default_budget),
    )


async def view_cart(db: AsyncSession, user: User) -> CartResponse:
    return await _build_cart_response(db, user)


def _validate_quantity(quantity: int) -> None:
    max_qty = get_settings().max_cart_item_quantity
    if quantity < 1 or quantity > max_qty:
        raise AppError(
            code="INVALID_QUANTITY",
            message=f"Quantity must be between 1 and {max_qty}",
            status_code=422,
        )


async def _load_and_validate_dish(
    db: AsyncSession, user: User, dish_id: str
) -> tuple[Dish, Restaurant]:
    dish = await db.scalar(select(Dish).where(Dish.id == dish_id))
    if dish is None:
        raise AppError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' not found",
            status_code=404,
        )

    restaurant = await db.scalar(
        select(Restaurant).where(Restaurant.id == dish.restaurant_id)
    )
    if restaurant is None:
        raise AppError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{dish.restaurant_id}' not found",
            status_code=404,
        )

    if not restaurant.is_open:
        raise AppError(
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant.name}' is currently closed",
            status_code=400,
        )

    eligibility = check_dish_eligibility(user=user, dish=dish, restaurant=restaurant)
    if not eligibility.eligible:
        primary_code = (
            eligibility.violations[0].code
            if eligibility.violations
            else "DIET_OR_ALLERGEN_VIOLATION"
        )
        raise AppError(
            code=primary_code,
            message="; ".join(eligibility.reasons),
            status_code=422,
            details={
                "reasons": eligibility.reasons,
                "violations": [
                    {"code": v.code, "message": v.message}
                    for v in eligibility.violations
                ],
            },
        )

    return dish, restaurant


async def add_to_cart(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartResponse:
    _validate_quantity(quantity)
    dish, _ = await _load_and_validate_dish(db, user, dish_id)

    cart = await get_or_create_locked_cart(db, user.id)
    if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise AppError(
                code="MIXED_RESTAURANT_CART",
                message=(
                    f"Cart already contains items from restaurant '{cart.restaurant_id}'. "
                    "Explicit replacement approval (replace_cart=true) or clearing the cart is required."
                ),
                status_code=409,
                details={
                    "existing_restaurant_id": cart.restaurant_id,
                    "new_restaurant_id": dish.restaurant_id,
                    "requires_replacement_approval": True,
                },
            )
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = dish.restaurant_id
    elif cart.restaurant_id is None:
        cart.restaurant_id = dish.restaurant_id

    existing_item = await db.scalar(
        select(CartItem)
        .where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        .with_for_update()
    )
    if existing_item is not None:
        new_quantity = existing_item.quantity + quantity
        _validate_quantity(new_quantity)
        existing_item.quantity = new_quantity
        existing_item.unit_price = dish.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )

    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)


async def update_cart_item(
    db: AsyncSession,
    user: User,
    *,
    item_id: UUID,
    quantity: int,
) -> CartResponse:
    _validate_quantity(quantity)
    cart = await get_or_create_locked_cart(db, user.id)

    item = await db.scalar(
        select(CartItem)
        .where(CartItem.id == item_id, CartItem.cart_id == cart.id)
        .with_for_update()
    )
    if item is None:
        raise AppError(
            code="CART_ITEM_NOT_FOUND",
            message="Cart item not found",
            status_code=404,
        )

    dish, _ = await _load_and_validate_dish(db, user, item.dish_id)
    item.quantity = quantity
    item.unit_price = dish.price
    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)


async def update_cart_item_by_dish(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int,
) -> CartResponse:
    _validate_quantity(quantity)
    cart = await get_or_create_locked_cart(db, user.id)
    item = await db.scalar(
        select(CartItem)
        .where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
        .with_for_update()
    )
    if item is None:
        raise AppError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in cart",
            status_code=404,
        )
    dish, _ = await _load_and_validate_dish(db, user, dish_id)
    item.quantity = quantity
    item.unit_price = dish.price
    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)


async def remove_cart_item(
    db: AsyncSession,
    user: User,
    *,
    item_id: UUID,
) -> CartResponse:
    cart = await get_or_create_locked_cart(db, user.id)
    item = await db.scalar(
        select(CartItem)
        .where(CartItem.id == item_id, CartItem.cart_id == cart.id)
        .with_for_update()
    )
    if item is None:
        raise AppError(
            code="CART_ITEM_NOT_FOUND",
            message="Cart item not found",
            status_code=404,
        )

    await db.delete(item)
    await db.flush()

    remaining = await db.scalar(
        select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1)
    )
    if remaining is None:
        cart.restaurant_id = None
    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)


async def remove_cart_item_by_dish(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
) -> CartResponse:
    cart = await get_or_create_locked_cart(db, user.id)
    item = await db.scalar(
        select(CartItem)
        .where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
        .with_for_update()
    )
    if item is None:
        raise AppError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in cart",
            status_code=404,
        )
    await db.delete(item)
    await db.flush()

    remaining = await db.scalar(
        select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1)
    )
    if remaining is None:
        cart.restaurant_id = None
    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)


async def clear_cart(db: AsyncSession, user: User) -> CartResponse:
    cart = await get_or_create_locked_cart(db, user.id)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.updated_at = _utc_now()
    await invalidate_active_confirmations(db, user.id)
    await db.commit()
    return await _build_cart_response(db, user)
