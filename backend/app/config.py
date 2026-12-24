import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[2]
    / "1797832421911-twiggy_genie_v1"
    / "twiggy_genie_v1"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "Twiggy Genie"
    api_v1_prefix: str = "/api"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"]
    )

    database_url: str = (
        "postgresql+asyncpg://twiggy:twiggy_dev_password@localhost:5432/twiggy_genie"
    )

    jwt_secret_key: str = "dev-only-insecure-secret-key-change-in-production-32chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    eval_token_expire_minutes: int = 60

    eval_rate_limit_max_requests: int = 120
    eval_rate_limit_window_seconds: int = 60
    chat_rate_limit_max_requests: int = 30
    chat_rate_limit_window_seconds: int = 60

    delivery_speed_kmph: float = 20.0
    confirmation_ttl_minutes: int = 10
    high_value_order_threshold: int = 2000
    max_cart_item_quantity: int = 20

    order_stage_accepted_seconds: int = 5
    order_stage_preparing_seconds: int = 15
    order_stage_out_for_delivery_seconds: int = 30
    order_stage_delivered_seconds: int = 45

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_whisper_model: str = "whisper-large-v3-turbo"

    voice_max_upload_bytes: int = 10 * 1024 * 1024
    voice_max_duration_seconds: int = 60
    voice_timeout_seconds: float = 20.0
    voice_rate_limit_max_requests: int = 30
    voice_rate_limit_window_seconds: int = 60

    context_weather_timeout_seconds: float = 3.0
    context_weather_cache_ttl_seconds: int = 600

    mcp_internal_url: str = Field(
        default_factory=lambda: f"http://127.0.0.1:{os.getenv('PORT', '8000').strip() or '8000'}/mcp"
    )
    agent_max_iterations: int = 6
    agent_max_tool_calls: int = 8
    agent_timeout_seconds: float = 45.0
    agent_model_retries: int = 2
    agent_model_timeout_seconds: float = 20.0

    gemini_input_cost_per_1m_usd: float | None = None
    gemini_output_cost_per_1m_usd: float | None = None
    groq_input_cost_per_1m_usd: float | None = None
    groq_output_cost_per_1m_usd: float | None = None

    dataset_dir: str = str(DEFAULT_DATASET_DIR)

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        url = str(value).strip()
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        parts = urlsplit(url)
        if parts.query:
            filtered = []
            for k, v in parse_qsl(parts.query, keep_blank_values=True):
                if k == "channel_binding":
                    continue
                if k == "sslmode":
                    filtered.append(("ssl", v))
                else:
                    filtered.append((k, v))
            url = urlunsplit(
                (parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment)
            )
        return url

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return [str(origin).strip().rstrip("/") for origin in value if str(origin).strip()]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment == "production":
            insecure_markers = (
                "dev-only-insecure",
                "change_me",
                "secret",
            )
            if len(self.jwt_secret_key) < 32 or any(
                m in self.jwt_secret_key.lower() for m in insecure_markers
            ):
                raise ValueError(
                    "Production JWT_SECRET_KEY must be at least 32 characters and not a development placeholder."
                )
            if "*" in self.cors_origins:
                raise ValueError(
                    "Wildcard '*' is not permitted in CORS_ORIGINS when ENVIRONMENT=production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
