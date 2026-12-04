"""Migrations apply, roll back and apply again — three times, on a database of their own."""

import ast
import asyncio
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.script import ScriptDirectory

from tests.database import ROOT, alembic_config

VERSIONS = ROOT / "migrations" / "versions"


def _fresh_database(container_url: str, name: str) -> str:
    """An empty database next to the shared one: rolling back to base here does not
    take the schema away from the other integration tests."""

    async def create() -> None:
        connection = await asyncpg.connect(container_url)
        try:
            await connection.execute(f'DROP DATABASE IF EXISTS "{name}"')  # name is ours
            await connection.execute(f'CREATE DATABASE "{name}"')
        finally:
            await connection.close()

    asyncio.run(create())
    return container_url.rsplit("/", 1)[0] + f"/{name}"


def _tables(url: str) -> set[str]:
    async def read() -> set[str]:
        connection = await asyncpg.connect(url)
        try:
            rows = await connection.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
            return {row["tablename"] for row in rows}
        finally:
            await connection.close()

    return asyncio.run(read())


@pytest.fixture
def empty_database_url(migrated_database_url: str) -> str:
    return _fresh_database(migrated_database_url, "migrations_check")


def test_upgrade_downgrade_upgrade_three_times(empty_database_url: str) -> None:
    """Some faults show only on the second upgrade, when a leftover of an incomplete
    rollback stands in the way of creating an object again."""
    config = alembic_config(empty_database_url)

    for _ in range(3):
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        assert _tables(empty_database_url) == {"alembic_version"}

    command.upgrade(config, "head")
    assert {"accounts", "bakeries", "pickup_points", "offers", "bookings"} <= _tables(
        empty_database_url
    )


def test_versions_form_one_chain() -> None:
    """Two heads mean two branches added migrations in parallel: merge them first."""
    script = ScriptDirectory.from_config(alembic_config("postgresql://unused"))

    assert len(script.get_heads()) == 1


def _function_body(path: Path, name: str) -> list[ast.stmt]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node.body
    raise AssertionError(f"{path.name}: no {name}()")


@pytest.mark.parametrize("path", sorted(VERSIONS.glob("*.py")), ids=lambda p: p.name)
def test_every_migration_has_a_real_downgrade(path: Path) -> None:
    """A rollback declared and left empty is a migration that cannot be undone."""
    statements = [
        s
        for s in _function_body(path, "downgrade")
        if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))  # docstring
    ]

    assert statements, f"{path.name}: downgrade() is empty"
    assert not all(isinstance(s, ast.Pass) for s in statements), f"{path.name}: only pass"
