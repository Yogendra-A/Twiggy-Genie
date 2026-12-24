from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.guardrails import normalize_allergens

DietType = Literal["veg", "nonveg", "jain", "eggetarian"]
LanguageType = Literal["en", "hinglish", "hi"]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    delivery_address: str | None = Field(default=None, max_length=500)
    city: str = Field(min_length=1, max_length=64)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int | None = Field(default=None, gt=0)

    @field_validator("name", "city")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank")
        return stripped

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    email: str
    is_eval: bool
    diet: DietType
    allergens: list[str]
    city: str
    default_budget: int | None
    preferred_language: LanguageType = "en"
    delivery_address: str | None
    lat: float | None
    lng: float | None
    created_at: datetime
    updated_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: ProfileResponse


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    delivery_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=1, max_length=64)
    diet: DietType | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, gt=0)
    preferred_language: LanguageType | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    @field_validator("name", "city")
    @classmethod
    def strip_optional_non_empty(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank")
        return stripped

    @field_validator("allergens")
    @classmethod
    def clean_optional_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_allergens(value)


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=64)
    budget: int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def strip_city(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("City cannot be blank")
        return stripped

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)


class EvalTokenResponse(BaseModel):
    token: str
