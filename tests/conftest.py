"""Shared fixtures."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from ostatki.app import create_app
from ostatki.config import Settings
from ostatki.logging import configure_logging
from tests.database import POSTGRES_IMAGE, ROOT, alembic_config
from tests.doubles import memory_storage

if TYPE_CHECKING:  # heavy imports only where the database is used
    import asyncpg
    from testcontainers.community.postgres import PostgresContainer

    from ostatki.adapters.postgres.db import Connection

TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"
TEST_JWT_SECRET = "test-secret-for-signing-tokens-0123456789"

LEVELS = ("unit", "integration", "contract", "e2e")
_DATABASE_FIXTURES = {"postgres_container", "migrated_database_url", "pool", "connection"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """The level of a test is the directory it lies in (docs/testing/strategy.md).

    A unit test that asks for the database is an error, not a slow unit test:
    the fast run `pytest tests/unit` must not start a container.
    """
    for item in items:
        level = item.path.parent.name
        if level not in LEVELS:
            raise pytest.UsageError(f"{item.nodeid}: a test lies in a level directory")
        item.add_marker(getattr(pytest.mark, level))
        uses = _DATABASE_FIXTURES & set(getattr(item, "fixturenames", ()))
        if level in ("unit", "contract") and uses:
            raise pytest.UsageError(f"{item.nodeid}: a {level} test uses {sorted(uses)}")


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep tests away from the machine: no application variables, no .env.

    Settings read .env from the working directory, so every test runs
    in an empty temporary directory. The list of variables comes from the
    settings class itself: a setting added later is cleaned without
    touching this fixture.
    """
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("BROKER_URL", "amqp://localhost:5672/")
    monkeypatch.setenv("CACHE_URL", "redis://localhost:6379/0")
    monkeypatch.chdir(tmp_path)
    # A test that built an application bound the log to its own captured output;
    # the next test starts with the log on its own output, not on a closed one
    configure_logging("warning", "test")


@pytest.fixture
def settings() -> Settings:
    """Settings for tests: explicit, not read from the developer machine.

    A setting that becomes required in a later work is added here
    and to .env.example in the same commit.
    """
    return Settings(
        environment="test",
        log_level="warning",
        app_version="0.0.0-test",
        broker_url="amqp://localhost:5672/",  # type: ignore[arg-type]
        cache_url="redis://localhost:6379/0",  # type: ignore[arg-type]
        database_url=TEST_DATABASE_URL,  # type: ignore[arg-type]
        jwt_secret=TEST_JWT_SECRET,  # type: ignore[arg-type]
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """Test client calling the application in-process, without a network server
    and without a database: the storage is in memory."""
    with TestClient(create_app(settings=settings, storage=memory_storage())) as test_client:
        yield test_client


# --- PostgreSQL in a container: integration tests only --------------------------------
#
# The container is started once per test run (seconds), migrations are applied once.
# Repository tests are isolated by rolling back a transaction (microseconds); tests of
# concurrent requests need committed rows and use their own fresh identifiers.


@pytest.fixture(scope="session")
def postgres_container() -> Iterator["PostgresContainer"]:
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer(POSTGRES_IMAGE, driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def migrated_database_url(postgres_container: "PostgresContainer") -> str:
    """Schema by migrations, development data by the seeds — the same path as anywhere."""
    from alembic import command

    url: str = postgres_container.get_connection_url()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def pool(migrated_database_url: str) -> AsyncIterator["asyncpg.Pool"]:
    import asyncpg

    created = await asyncpg.create_pool(migrated_database_url, min_size=1, max_size=6)
    async with created.acquire() as connection:
        for seed in sorted((ROOT / "seeds").glob("*.sql")):
            await connection.execute(seed.read_text(encoding="utf-8"))
    try:
        yield created
    finally:
        await created.close()


@pytest_asyncio.fixture(loop_scope="session")
async def connection(pool: "asyncpg.Pool") -> AsyncIterator["Connection"]:
    """Each repository test runs inside a transaction rolled back afterwards."""
    async with pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            yield conn
        finally:
            await transaction.rollback()


@pytest_asyncio.fixture(loop_scope="session")
async def empty_catalog(pool: "asyncpg.Pool") -> None:
    """A test through the API starts with no offers and no bookings.

    API tests commit: the service has its own pool, a test cannot roll it back.
    Without this, lists gathered what earlier tests left — the nearby list is cut
    at 50 offers, and a repeated run lost the new offer behind older ones at the
    same distance (docs/testing/flaky.md). Bakeries and accounts of the seeds stay.
    """
    await pool.execute("TRUNCATE booking_status_changes, bookings, offers, idempotency_keys")


@pytest.fixture
def database_settings(
    settings: Settings, migrated_database_url: str, pool: object, empty_catalog: None
) -> Settings:
    """The service on the test database; `pool` has loaded the seeds."""
    return settings.model_copy(update={"database_url": migrated_database_url})


@pytest.fixture
def api(database_settings: Settings) -> Iterator[TestClient]:
    """The application as deployed: HTTP in front, PostgreSQL behind."""
    with TestClient(create_app(settings=database_settings)) as client:
        yield client
