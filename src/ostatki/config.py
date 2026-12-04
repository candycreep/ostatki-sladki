"""Application settings loaded from the environment."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn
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


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, built once."""
    return Settings()  # type: ignore[call-arg]
