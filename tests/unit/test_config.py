"""Settings parsing and validation."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ostatki.config import Settings

VALID_DATABASE_URL = "postgresql://user:secret@localhost:5432/ostatki"
VALID_JWT_SECRET = "a-long-enough-secret-for-signing-0123456789"


@pytest.fixture(autouse=True)
def _signing_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test here starts with the required secret set; tests of the secret unset it."""
    monkeypatch.setenv("JWT_SECRET", VALID_JWT_SECRET)


def test_defaults_are_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    # arrange
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)

    # act
    settings = Settings()  # type: ignore[call-arg]

    # assert
    assert settings.port == 8080
    assert settings.log_level == "info"
    assert settings.environment == "development"
    assert settings.app_version == "0.0.0-dev"


def test_missing_database_url_is_rejected() -> None:
    with pytest.raises(ValidationError) as error:
        Settings()  # type: ignore[call-arg]

    assert "database_url" in str(error.value)


@pytest.mark.parametrize(
    "raw",
    [
        "mysql://user:secret@localhost:3306/ostatki",
        "localhost:5432/ostatki",
        "not a url",
        "",
    ],
    ids=["other-scheme", "no-scheme", "free-text", "empty"],
)
def test_malformed_database_url_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("DATABASE_URL", raw)

    with pytest.raises(ValidationError, match="database_url"):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", 1),
        ("80", 80),
        ("8080", 8080),
        ("65535", 65535),
    ],
    ids=["min", "privileged", "default", "max"],
)
def test_port_is_parsed(monkeypatch: pytest.MonkeyPatch, raw: str, expected: int) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("PORT", raw)

    assert Settings().port == expected  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "raw",
    ["0", "-1", "65536", "70000", "abc", "", "8080.5"],
    ids=["zero", "negative", "above-max", "far-above-max", "letters", "empty", "fractional"],
)
def test_invalid_port_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("PORT", raw)

    with pytest.raises(ValidationError, match="port"):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize("raw", ["debug", "info", "warning", "error"])
def test_known_log_level_is_accepted(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LOG_LEVEL", raw)

    assert Settings().log_level == raw  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "raw",
    ["verbose", "INFO ", "trace", "none", "critical"],
    ids=["verbose", "trailing-space", "trace", "none", "critical"],
)
def test_unknown_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LOG_LEVEL", raw)

    with pytest.raises(ValidationError, match="log_level"):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize("raw", ["staging", "prod", "dev", ""])
def test_unknown_environment_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("ENVIRONMENT", raw)

    with pytest.raises(ValidationError, match="environment"):
        Settings()  # type: ignore[call-arg]


def test_empty_app_version_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """/version must never answer with an empty string."""
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("APP_VERSION", "")

    with pytest.raises(ValidationError, match="app_version"):
        Settings()  # type: ignore[call-arg]


def test_settings_are_read_from_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"DATABASE_URL={VALID_DATABASE_URL}\nPORT=9000\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)  # type: ignore[call-arg]

    assert settings.port == 9000


def test_environment_variable_overrides_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"DATABASE_URL={VALID_DATABASE_URL}\nPORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("PORT", "9001")

    assert Settings(_env_file=env_file).port == 9001  # type: ignore[call-arg]


def test_unknown_key_in_env_file_is_rejected(tmp_path: Path) -> None:
    """A typo in .env must not pass silently."""
    env_file = tmp_path / ".env"
    env_file.write_text(f"DATABASE_URL={VALID_DATABASE_URL}\nLOG_LEVL=info\n", encoding="utf-8")

    with pytest.raises(ValidationError, match="extra_forbidden"):
        Settings(_env_file=env_file)  # type: ignore[call-arg]


def test_unknown_environment_variable_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Documents the limit: only declared fields are read from the environment."""
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LOG_LEVL", "debug")

    assert Settings().log_level == "info"  # type: ignore[call-arg]


# --- lab 4B: the signing secret of access tokens ----------------------------------------


def test_missing_signing_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """No default: with a known secret anyone could sign an access token."""
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.delenv("JWT_SECRET")

    with pytest.raises(ValidationError, match="jwt_secret"):
        Settings()  # type: ignore[call-arg]


def test_short_signing_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("JWT_SECRET", "short")

    with pytest.raises(ValidationError, match="jwt_secret"):
        Settings()  # type: ignore[call-arg]


def test_signing_secret_is_not_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    """SecretStr: logging the whole settings object does not leak the secret."""
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)

    settings = Settings()  # type: ignore[call-arg]

    assert VALID_JWT_SECRET not in repr(settings)
    assert VALID_JWT_SECRET not in str(settings.model_dump())


@pytest.mark.parametrize("minutes", [0, 61])
def test_access_token_lifetime_is_bounded(monkeypatch: pytest.MonkeyPatch, minutes: int) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("ACCESS_TOKEN_TTL_MINUTES", str(minutes))

    with pytest.raises(ValidationError, match="access_token_ttl_minutes"):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize("field", ["BROKER_URL", "CACHE_URL"])
def test_async_addresses_are_required(monkeypatch: pytest.MonkeyPatch, field: str) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.delenv(field)
    with pytest.raises(ValidationError, match=field.lower()):
        Settings()  # type: ignore[call-arg]
