"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Rider Admin Cockpit & Configuration Center"
    app_version: str = "1.0.0"
    api_prefix: str = "/api/v1"
    environment: str = "development"

    database_url: str = "sqlite+aiosqlite:///./data/cockpit.db"
    redis_url: str | None = None

    jwt_secret: str = "dev-replace-with-32-byte-jwt-secret-key-2026"
    jwt_algorithm: str = "HS256"
    jwt_exp_minutes: int = 240

    webhook_signing_secret: str = "dev-replace-with-32-byte-webhook-hmac-secret"
    task1_webhook_url: str | None = None

    default_design_capacity: int = 120
    auto_seed_on_empty: bool = True
    allow_demo_login: bool = True

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:8000",
        ]
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
