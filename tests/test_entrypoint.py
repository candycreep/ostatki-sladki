"""python -m ostatki: settings are checked before the server starts."""

from typing import Any

import pytest
from pydantic import ValidationError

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
    server_calls: list[dict[str, Any]],
) -> None:
    with pytest.raises(ValidationError, match="database_url"):
        entrypoint.main()

    assert server_calls == []


def test_server_is_started_with_settings_from_environment(
    monkeypatch: pytest.MonkeyPatch, server_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/ostatki")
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

    entrypoint.main()

    assert server_calls[0]["log_config"] is None
    assert server_calls[0]["access_log"] is False
