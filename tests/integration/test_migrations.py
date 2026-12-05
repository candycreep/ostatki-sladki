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


def test_expansion_copies_every_finished_booking_into_the_changes(empty_database_url: str) -> None:
    """Migration 0004 moves the data, not only the schema: no reason is lost."""
    config = alembic_config(empty_database_url)
    command.upgrade(config, "0003")

    async def fill_and_read() -> list[tuple[str, str | None, str | None]]:
        connection = await asyncpg.connect(empty_database_url)
        try:
            # Only the bakeries: the accounts seed has columns of a later version
            await connection.execute((ROOT / "seeds" / "01_bakeries.sql").read_text("utf-8"))
            await connection.execute(_BOOKINGS_BEFORE_0004)
            await asyncio.to_thread(command.upgrade, config, "0004")
            rows = await connection.fetch(
                "SELECT to_status, reason, changed_by::text AS changed_by"
                "  FROM booking_status_changes ORDER BY to_status"
            )
            return [(r["to_status"], r["reason"], r["changed_by"]) for r in rows]
        finally:
            await connection.close()

    assert asyncio.run(fill_and_read()) == [
        ("cancelled_by_bakery", "Печь сломалась", "a0000000-0000-4000-8000-000000000011"),
        ("cancelled_by_buyer", None, "a0000000-0000-4000-8000-000000000001"),
        ("issued", None, "a0000000-0000-4000-8000-000000000012"),
    ]


_BOOKINGS_BEFORE_0004 = """
    INSERT INTO accounts (id, email, kind) VALUES
      ('a0000000-0000-4000-8000-000000000001', 'buyer1@example.com', 'buyer'),
      ('a0000000-0000-4000-8000-000000000002', 'buyer2@example.com', 'buyer'),
      ('a0000000-0000-4000-8000-000000000011', 'admin@kolosok.example.com', 'staff'),
      ('a0000000-0000-4000-8000-000000000012', 'seller@kolosok.example.com', 'staff');
    INSERT INTO offers (id, bakery_id, pickup_point_id, title, contents, regular_price_kopecks,
                        reduced_price_kopecks, bundle_count, remaining,
                        window_starts_at, window_ends_at)
    VALUES ('e0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000001',
            'd0000000-0000-4000-8000-000000000001', 'Набор', 'хлеб', 36000, 15000, 6, 6,
            '2030-10-14 19:00+06', '2030-10-14 20:30+06');
    INSERT INTO bookings (id, offer_id, bakery_id, buyer_id, bundle_count, pickup_code, status,
                          created_at, issued_at, issued_by, cancelled_at, cancelled_by,
                          cancel_reason)
    VALUES
      (gen_random_uuid(), 'e0000000-0000-4000-8000-000000000001',
       'b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 1,
       'AAAAAA', 'created', now(), NULL, NULL, NULL, NULL, NULL),
      (gen_random_uuid(), 'e0000000-0000-4000-8000-000000000001',
       'b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000002', 1,
       'BBBBBB', 'issued', now(), now(), 'a0000000-0000-4000-8000-000000000012', NULL, NULL,
       NULL),
      (gen_random_uuid(), 'e0000000-0000-4000-8000-000000000001',
       'b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 1,
       'CCCCCC', 'cancelled_by_buyer', now(), NULL, NULL, now(),
       'a0000000-0000-4000-8000-000000000001', NULL),
      (gen_random_uuid(), 'e0000000-0000-4000-8000-000000000001',
       'b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000002', 1,
       'DDDDDD', 'cancelled_by_bakery', now(), NULL, NULL, now(),
       'a0000000-0000-4000-8000-000000000011', 'Печь сломалась');
"""


def test_contraction_rollback_brings_authors_and_reasons_back(empty_database_url: str) -> None:
    """Rolling back 0005 restores the columns and fills them from the changes."""
    config = alembic_config(empty_database_url)
    command.upgrade(config, "0003")

    async def scenario() -> list[tuple[str, str | None, str | None, str | None]]:
        connection = await asyncpg.connect(empty_database_url)
        try:
            # Only the bakeries: the accounts seed has columns of a later version
            await connection.execute((ROOT / "seeds" / "01_bakeries.sql").read_text("utf-8"))
            await connection.execute(_BOOKINGS_BEFORE_0004)
            await asyncio.to_thread(command.upgrade, config, "head")
            await asyncio.to_thread(command.downgrade, config, "0004")
            rows = await connection.fetch(
                "SELECT status, issued_by::text AS issued_by, cancelled_by::text AS cancelled_by,"
                "       cancel_reason FROM bookings WHERE status <> 'created' ORDER BY status"
            )
            return [
                (r["status"], r["issued_by"], r["cancelled_by"], r["cancel_reason"]) for r in rows
            ]
        finally:
            await connection.close()

    assert asyncio.run(scenario()) == [
        ("cancelled_by_bakery", None, "a0000000-0000-4000-8000-000000000011", "Печь сломалась"),
        ("cancelled_by_buyer", None, "a0000000-0000-4000-8000-000000000001", None),
        ("issued", "a0000000-0000-4000-8000-000000000012", None, None),
    ]


def test_contract_removes_only_the_three_legacy_columns(empty_database_url: str) -> None:
    config = alembic_config(empty_database_url)

    async def booking_columns() -> set[str]:
        conn = await asyncpg.connect(empty_database_url)
        try:
            rows = await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'bookings'"
            )
            return {row["column_name"] for row in rows}
        finally:
            await conn.close()

    command.upgrade(config, "0004")
    before = asyncio.run(booking_columns())
    legacy = {"issued_by", "cancelled_by", "cancel_reason"}
    assert legacy <= before
    command.upgrade(config, "0005")
    assert asyncio.run(booking_columns()) == before - legacy
    command.downgrade(config, "0004")
    assert asyncio.run(booking_columns()) == before


def test_open_window_index_can_be_removed_without_rebuilding_offers(
    empty_database_url: str,
) -> None:
    config = alembic_config(empty_database_url)

    async def definition() -> str | None:
        conn = await asyncpg.connect(empty_database_url)
        try:
            value: str | None = await conn.fetchval(
                "SELECT indexdef FROM pg_indexes WHERE tablename='offers' "
                "AND indexname='offers_open_window_idx'"
            )
            return value
        finally:
            await conn.close()

    command.upgrade(config, "0009")
    index = asyncio.run(definition())
    assert index and "(window_ends_at)" in index and "'active'" in index
    command.downgrade(config, "0008")
    assert asyncio.run(definition()) is None
