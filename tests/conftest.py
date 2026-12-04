"""Shared fixtures."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from ostatki.app import create_app
from ostatki.config import Settings
from tests.doubles import memory_storage

if TYPE_CHECKING:  # heavy imports only where the database is used
    import asyncpg
    from alembic.config import Config
    from testcontainers.community.postgres import PostgresContainer

    from ostatki.adapters.postgres.db import Connection

TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"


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
    monkeypatch.chdir(tmp_path)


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
        database_url=TEST_DATABASE_URL,  # type: ignore[arg-type]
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

ROOT = Path(__file__).resolve().parents[1]  # tests run in a temporary directory
POSTGRES_IMAGE = "postgres:17-alpine"  # the version of compose.yaml


def alembic_config(database_url: str) -> "Config":
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    config.attributes["configure_logger"] = False  # keep the structured log handlers
    return config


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
