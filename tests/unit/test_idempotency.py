"""Repeat keys (AC-01.2, AC-03.7) without a database: the rule, not the storage.

Gap П-5 of docs/testing/metrics.md: the repeat with the same key and another body
was checked nowhere, and services/idempotency.py was covered by the fast tests
at 26 % — only the API tests over PostgreSQL went through it.
"""

from datetime import UTC, datetime

import pytest

from ostatki.adapters.in_memory import InMemoryIdempotencyKeys
from ostatki.domain.access.errors import IdempotencyKeyReused
from ostatki.services.idempotency import fingerprint, once

NOW = datetime(2030, 10, 14, 12, 0, tzinfo=UTC)
BODY = {"offer_id": "o-1", "bundle_count": 2}


class Work:
    """The operation under the key: counts how many times it really ran."""

    def __init__(self) -> None:
        self.done: dict[str, dict[str, object]] = {}

    async def perform(self) -> dict[str, object]:
        made: dict[str, object] = {"id": f"booking-{len(self.done) + 1}"}
        self.done[str(made["id"])] = made
        return made

    async def load(self, resource_id: str) -> dict[str, object] | None:
        return self.done.get(resource_id)


async def _book(
    keys: InMemoryIdempotencyKeys,
    work: Work,
    key: str | None,
    body: dict[str, object] = BODY,
    owner: str = "buyer-1",
) -> tuple[dict[str, object], bool]:
    return await once(
        keys,
        owner=owner,
        operation="create_booking",
        key=key,
        request=body,
        now=NOW,
        perform=work.perform,
        load=work.load,
        identify=lambda made: str(made["id"]),
    )


async def test_without_a_key_every_request_is_new() -> None:
    keys, work = InMemoryIdempotencyKeys(), Work()

    first, created_first = await _book(keys, work, None)
    second, created_second = await _book(keys, work, None)

    assert first != second
    assert created_first and created_second
    assert len(work.done) == 2


async def test_repeat_with_the_same_key_and_body_returns_the_first_result() -> None:
    keys, work = InMemoryIdempotencyKeys(), Work()

    first, created = await _book(keys, work, "k-1")
    repeat, created_again = await _book(keys, work, "k-1", {"bundle_count": 2, "offer_id": "o-1"})

    assert repeat == first
    assert (created, created_again) == (True, False)
    assert len(work.done) == 1


async def test_same_key_with_another_body_is_rejected_and_does_nothing() -> None:
    """Not «the first result» — that would silently drop what the client asked for now."""
    keys, work = InMemoryIdempotencyKeys(), Work()
    await _book(keys, work, "k-1")

    with pytest.raises(IdempotencyKeyReused):
        await _book(keys, work, "k-1", {**BODY, "bundle_count": 3})

    assert len(work.done) == 1


async def test_keys_of_different_owners_do_not_meet() -> None:
    keys, work = InMemoryIdempotencyKeys(), Work()

    mine, _ = await _book(keys, work, "k-1", owner="buyer-1")
    theirs, created = await _book(keys, work, "k-1", owner="buyer-2")

    assert mine != theirs
    assert created is True


async def test_claim_whose_resource_is_gone_does_the_work_again() -> None:
    """The first attempt claimed the key and its result is not there: the repeat performs."""
    keys, work = InMemoryIdempotencyKeys(), Work()
    await _book(keys, work, "k-1")
    work.done.clear()

    again, created = await _book(keys, work, "k-1")

    assert created is True
    assert again in work.done.values()


def test_fingerprint_ignores_the_order_of_fields_but_not_the_operation() -> None:
    assert fingerprint("create_booking", {"a": 1, "b": 2}) == fingerprint(
        "create_booking", {"b": 2, "a": 1}
    )
    assert fingerprint("create_booking", BODY) != fingerprint("publish_offer", BODY)
    assert fingerprint("create_booking", BODY) != fingerprint(
        "create_booking", {**BODY, "bundle_count": 3}
    )
