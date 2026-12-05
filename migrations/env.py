"""Alembic environment: migrations are plain SQL, run over the asyncpg driver.

The database address comes from the service settings (DATABASE_URL), like every
other setting — alembic.ini holds no address. A caller may pass one explicitly
(tests do: the address of their container) through `sqlalchemy.url`.

SQLAlchemy is used only as Alembic's connection layer: there are no table
models and no autogeneration (ADR-0006). Every migration is written by hand.
"""

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

# Alembic's logging setup is for the command line. Called from tests or from
# the application it would replace the structured log handlers (lab 3A).
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _database_url() -> str:
    url = config.get_main_option("sqlalchemy.url") or os.environ.get("DATABASE_URL")
    if not url:
        # The .env of a developer machine; migrations need the address, nothing else —
        # not the signing secret of the service
        from ostatki.config import get_settings

        url = str(get_settings().database_url)
    # The same address the service uses, with the async driver named for SQLAlchemy
    return url.replace("postgresql://", "postgresql+asyncpg://", 1)


def run_migrations_offline() -> None:
    """Print the SQL instead of running it: `alembic upgrade head --sql`."""
    context.configure(url=_database_url(), target_metadata=None, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()


async def _run_async() -> None:
    engine = async_engine_from_config(
        {"sqlalchemy.url": _database_url()}, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(_run_async())
