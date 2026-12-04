"""python -m ostatki: settings are checked before the server starts."""

import json
from typing import Any

import pytest

from ostatki import __main__ as entrypoint
from ostatki.config import get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    """get_settings caches the first result; each test builds its own."""
    get_settings.cache_clear()


@pytest.fixture
def server_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Spy in place of uvicorn.run: records how the server would be started.

    uvicorn is a library we do not own, so the seam is a module-level
    replacement rather than an argument.
    """
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        entrypoint.uvicorn, "run", lambda app, **options: calls.append({"app": app, **options})
    )
    return calls


def test_service_does_not_start_without_database_url(
    server_calls: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        entrypoint.main()

    record = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert stop.value.code == 1
    assert record["event"] == "settings_invalid"
    assert record["error"] == "ValidationError"
    assert record["problems"][0]["field"] == "database_url"
    assert record["problems"][0]["type"] == "missing"
    assert server_calls == []


@pytest.mark.parametrize(
    ("name", "value", "field"),
    [
        ("DATABASE_URL", "mysql://ostatki:s3cr3t-pass@db:3306/ostatki", "database_url"),
        ("PORT", "s3cr3t-pass", "port"),
    ],
    ids=["database-url", "port"],
)
def test_rejected_value_is_not_quoted_in_the_log(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    server_calls: list[dict[str, Any]],
    name: str,
    value: str,
    field: str,
) -> None:
    """The field is named; its value — possibly a password — is not (NFR-05)."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/ostatki")
    monkeypatch.setenv("JWT_SECRET", "test-secret-for-signing-tokens-0123456789")
    monkeypatch.setenv(name, value)

    with pytest.raises(SystemExit):
        entrypoint.main()

    output = capsys.readouterr().out
    assert field in output
    assert "s3cr3t-pass" not in output


def test_server_is_started_with_settings_from_environment(
    monkeypatch: pytest.MonkeyPatch, server_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/ostatki")
    monkeypatch.setenv("JWT_SECRET", "test-secret-for-signing-tokens-0123456789")
    monkeypatch.setenv("PORT", "9090")

    entrypoint.main()

    (call,) = server_calls
    assert call["app"] == "ostatki.app:create_app"
    assert call["factory"] is True
    assert call["port"] == 9090
    assert call["host"] == "0.0.0.0"


def test_server_does_not_install_its_own_log_format(
    monkeypatch: pytest.MonkeyPatch, server_calls: list[dict[str, Any]]
) -> None:
    """Two formats in one stream cannot be parsed by field."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/ostatki")
    monkeypatch.setenv("JWT_SECRET", "test-secret-for-signing-tokens-0123456789")

    entrypoint.main()

    assert server_calls[0]["log_config"] is None
    assert server_calls[0]["access_log"] is False


async def test_unreachable_database_is_named_without_its_password(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The pool is created at start-up: an unreachable database stops the start and says
    so in one record. The address holds the password, so it is not logged (NFR-05)."""
    from ostatki.adapters.postgres.db import create_pool
    from ostatki.logging import configure_logging

    configure_logging("info", "production")

    with pytest.raises(OSError):
        await create_pool("postgresql://ostatki:s3cr3t-pass@127.0.0.1:9/ostatki")

    out = capsys.readouterr().out
    assert '"event": "database_unreachable"' in out
    assert "s3cr3t-pass" not in out
