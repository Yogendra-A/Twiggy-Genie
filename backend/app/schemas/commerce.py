from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import DietType

OrderStatusType = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class ETAInfo(BaseModel):
    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    coordinate_source: str
    methodology: str


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    untrusted_description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta: ETAInfo


class RestaurantSearchResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[RestaurantSummary]


class DishMenuItem(BaseModel):
    id: str
    restaurant_id: str
    name: str
    price: int
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    prep_minutes: int
    rating: float
    eligible: bool
    ineligibility_reasons: list[str]


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantSummary
    total_dishes: int
    dishes: list[DishMenuItem]


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1)


class CartItemResponse(BaseModel):
    id: UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[str]
    prep_minutes: int


class BudgetStatus(BaseModel):
    default_budget: int | None
    is_over_budget: bool
    remaining_budget: int | None
    warning: str | None


class CartResponse(BaseModel):
    cart_id: UUID | None
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    items: list[CartItemResponse]
    item_count: int
    subtotal: int
    budget_status: BudgetStatus


class PreviewOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_address: str | None = Field(default=None, max_length=500)
    max_budget: int | None = Field(default=None, gt=0)


class PreviewOrderResponse(BaseModel):
    confirmation_token: str
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemResponse]
    total_amount: int
    estimated_eta: ETAInfo
    requires_high_value_confirm: bool
    high_value_confirmed: bool
    high_value_challenge_token: str | None
    high_value_threshold: int
    explicit_max_budget: int | None
    budget_status: BudgetStatus
    expires_at: datetime


class ConfirmHighValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_token: str = Field(min_length=1, max_length=128)
    challenge_token: str = Field(min_length=1, max_length=128)


class ConfirmHighValueResponse(BaseModel):
    confirmation_token: str
    high_value_confirmed: bool
    total_amount: int
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_token: str = Field(min_length=1, max_length=128)
    confirm_high_value: bool = False
    high_value_challenge_token: str | None = Field(default=None, max_length=128)
    delivery_address: str | None = Field(default=None, max_length=500)


class OrderItemSnapshot(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int


class OrderStatusEventResponse(BaseModel):
    status: OrderStatusType
    note: str | None
    created_at: datetime


class OrderResponse(BaseModel):
    id: UUID
    order_code: str
    restaurant_id: str
    restaurant_name: str
    status: OrderStatusType
    total_amount: int
    delivery_address: str
    eta_minutes: int
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemSnapshot]
    status_events: list[OrderStatusEventResponse]


class OrderListResponse(BaseModel):
    items: list[OrderResponse]


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=250)


class RestaurantSearchParams(BaseModel):
    city: str | None = None
    query: str | None = None
    cuisine: str | None = None
    diet: DietType | None = None
    allergens: list[str] | None = None
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    max_price: int | None = Field(default=None, gt=0)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    max_eta: int | None = Field(default=None, gt=0)
    price_band: int | None = Field(default=None, ge=1, le=4)
    only_open: bool = True
    respect_user_constraints: bool = True
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
