"""Application settings loaded from the environment."""

from functools import lru_cache
from typing import Literal

from pydantic import AmqpDsn, AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]
Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    """Runtime configuration.

    Values come from environment variables; a local .env file is read
    for convenience during development. Unknown keys in that file are
    rejected so that a typo does not pass silently. Unknown environment
    variables cannot be rejected: the process environment holds hundreds
    of unrelated names, and only declared fields are read from it.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        case_sensitive=False,
    )

    port: int = Field(default=8080, ge=1, le=65535)
    log_level: LogLevel = "info"
    environment: Environment = "development"
    app_version: str = Field(default="0.0.0-dev", min_length=1)

    # Required: no default. A service started without it must refuse to run
    # instead of silently connecting to a database nobody meant.
    database_url: PostgresDsn
    broker_url: AmqpDsn
    cache_url: RedisDsn
    cache_ttl_seconds: int = Field(default=5, ge=1, le=60)
    smtp_host: str = Field(default="mailpit", min_length=1)
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    max_attempts: int = Field(default=3, ge=1, le=10)
    prefetch: int = Field(default=8, ge=1, le=100)

    # Required, no default: with a known default anyone could sign tokens.
    # SecretStr prints as stars, so logging the settings does not leak it.
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)  # NFR-02: at most 15
    refresh_token_ttl_days: int = Field(default=30, ge=1, le=90)  # ADR-0004

    # Origins allowed to call the API from a browser (lab 8). A list, never "*":
    # a wildcard allows any site and does not work with credentials.
    cors_allowed_origins: list[str] = Field(default_factory=list)

    # Address search (FR-02, places). Without it the operation answers 503.
    geocoder_url: AnyHttpUrl | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, built once."""
    return Settings()  # type: ignore[call-arg]
