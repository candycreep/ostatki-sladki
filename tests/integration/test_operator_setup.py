"""FR-31: the operator sets up a bakery. Gap found by the traceability matrix in lab 5:
a Must requirement of the MVP with neither code nor check.

There is no operator command yet (docs/testing/metrics.md, П-1). The bakeries of
seeds/01_bakeries.sql and seeds/02_accounts.sql are set up the way the operator does
it today — an SQL file on the server — so these tests check what that way already
guarantees: AC-31.1 end to end, AC-31.3 and AC-31.4 by the constraints of the schema.
AC-31.2 (address not recognised) and AC-31.5 need the command itself.
"""

import uuid

import asyncpg
import pytest
from fastapi.testclient import TestClient

from ostatki.adapters.postgres.db import Connection
from tests.api_helpers import KHLEBNITSA, auth, offer_body


def test_bakery_set_up_by_the_operator_publishes_from_the_first_evening(api: TestClient) -> None:
    """AC-31.1: the bakery, its pickup point with coordinates, its administrator who
    signs in and publishes; the offer is found near the point."""
    admin = auth(api, "admin@hlebnitsa.example.com")

    me = api.get("/v1/accounts/current", headers=admin).json()
    published = api.post(f"/v1/bakeries/{KHLEBNITSA}/offers", json=offer_body(), headers=admin)
    nearby = api.get("/v1/offers", params={"lat": 55.0264, "lon": 73.2904, "radius_m": 500})

    assert me["role"] == "admin"
    assert me["bakery"]["name"] == "Хлебница"
    assert published.status_code == 201, published.text
    assert [i["offer"]["id"] for i in nearby.json()["items"]] == [published.json()["id"]]


@pytest.mark.asyncio(loop_scope="session")
async def test_second_pickup_point_of_a_bakery_is_refused(connection: Connection) -> None:
    """AC-31.3: one pickup point per bakery (C-11)."""
    with pytest.raises(asyncpg.UniqueViolationError) as raised:
        await connection.execute(
            "INSERT INTO pickup_points (id, bakery_id, address, latitude, longitude, time_zone)"
            " VALUES ($1, $2, 'Омск, ул. Ленина, 12', 54.98, 73.37, 'Asia/Omsk')",
            uuid.uuid4(),
            uuid.UUID(KHLEBNITSA),
        )

    assert raised.value.constraint_name == "pickup_points_one_per_bakery"


@pytest.mark.asyncio(loop_scope="session")
async def test_staff_account_with_a_taken_email_is_refused(connection: Connection) -> None:
    """AC-31.4: the e-mail of an existing account cannot be given to a new one."""
    with pytest.raises(asyncpg.UniqueViolationError) as raised:
        await connection.execute(
            "INSERT INTO accounts (id, email, kind) VALUES ($1, 'buyer1@example.com', 'staff')",
            uuid.uuid4(),
        )

    assert raised.value.constraint_name == "accounts_email_unique"
