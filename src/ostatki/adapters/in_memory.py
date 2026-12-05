"""Storage in memory: the fake for scenario tests and for HTTP tests without a database.

It keeps the rules of the ports, not those of the database: there is no
foreign key here, so a booking for a buyer without an account is accepted.
Such rules are checked by the integration tests against PostgreSQL.
"""

from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

from ostatki.domain.access.errors import EmailTaken
from ostatki.domain.access.model import Account, AccountId, Email, Membership
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, BookingStatus, Offer, PickupCode
from ostatki.ports.access import StoredRefreshToken
from ostatki.ports.idempotency import EarlierAttempt


class InMemoryOfferRepository:
    def __init__(self) -> None:
        self._offers: dict[OfferId, Offer] = {}

    async def get(self, offer_id: OfferId) -> Offer | None:
        return self._offers.get(offer_id)

    async def save(self, offer: Offer) -> None:
        self._offers[offer.id] = offer


class InMemoryBookingRepository:
    def __init__(self) -> None:
        self._bookings: dict[BookingId, Booking] = {}

    async def add(self, booking: Booking) -> None:
        self._bookings[booking.id] = booking

    async def find_active(self, buyer_id: BuyerId, offer_id: OfferId) -> Booking | None:
        return next(
            (
                booking
                for booking in self._bookings.values()
                if booking.buyer_id == buyer_id
                and booking.offer_id == offer_id
                and booking.is_active
            ),
            None,
        )

    async def code_in_use(self, bakery_id: BakeryId, code: PickupCode) -> bool:
        return any(
            booking.bakery_id == bakery_id and booking.is_active and booking.pickup_code == code
            for booking in self._bookings.values()
        )

    async def get(self, booking_id: BookingId) -> Booking | None:
        return self._bookings.get(booking_id)

    async def find_by_code(self, bakery_id: BakeryId, code: PickupCode) -> Booking | None:
        held = [
            booking
            for booking in self._bookings.values()
            if booking.bakery_id == bakery_id
            and booking.pickup_code == code
            and booking.status in (BookingStatus.CREATED, BookingStatus.ISSUED)
        ]
        # The created one first, then the most recent issued one
        held.sort(key=lambda b: (b.status is BookingStatus.CREATED, b.created_at), reverse=True)
        return held[0] if held else None

    async def save(self, booking: Booking) -> None:
        self._bookings[booking.id] = booking


class InMemoryPickupPoints:
    """Pickup points known to the test: bakery → time zone of its point."""

    def __init__(self, zones: dict[BakeryId, ZoneInfo] | None = None) -> None:
        self._zones = dict(zones or {})

    def add(self, bakery_id: BakeryId, zone: ZoneInfo) -> None:
        self._zones[bakery_id] = zone

    async def time_zone_of(self, bakery_id: BakeryId) -> ZoneInfo | None:
        return self._zones.get(bakery_id)


class InMemoryAccounts:
    def __init__(self) -> None:
        self._accounts: dict[AccountId, Account] = {}
        self._memberships: dict[AccountId, Membership] = {}

    def add_membership(self, account_id: AccountId, membership: Membership) -> None:
        self._memberships[account_id] = membership

    async def add(self, account: Account) -> None:
        if any(a.email == account.email for a in self._accounts.values()):
            raise EmailTaken(f"{account.email} is registered")
        self._accounts[account.id] = account

    async def find_by_email(self, email: Email) -> Account | None:
        return next((a for a in self._accounts.values() if a.email == email), None)

    async def get(self, account_id: AccountId) -> Account | None:
        return self._accounts.get(account_id)

    async def membership(self, account_id: AccountId) -> Membership | None:
        return self._memberships.get(account_id)

    def disable(self, account_id: AccountId) -> None:
        self._accounts[account_id] = replace(self._accounts[account_id], disabled=True)


class InMemoryRefreshTokens:
    def __init__(self) -> None:
        # id → (account, hash, expires_at, revoked)
        self._tokens: dict[str, tuple[AccountId, str, datetime, bool]] = {}

    async def add(
        self,
        token_id: str,
        account_id: AccountId,
        token_hash: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None:
        self._tokens[token_id] = (account_id, token_hash, expires_at, False)

    async def take(self, token_hash: str, now: datetime) -> StoredRefreshToken | None:
        for token_id, (account, digest, expires_at, revoked) in self._tokens.items():
            if digest == token_hash and not revoked and expires_at > now:
                self._tokens[token_id] = (account, digest, expires_at, True)
                return StoredRefreshToken(token_id, account)
        return None

    async def revoke(self, token_id: str, now: datetime) -> None:
        if token_id in self._tokens:
            account, digest, expires_at, _ = self._tokens[token_id]
            self._tokens[token_id] = (account, digest, expires_at, True)


class InMemoryIdempotencyKeys:
    def __init__(self) -> None:
        self._keys: dict[tuple[str, str, str], EarlierAttempt] = {}

    async def claim(
        self, owner: str, operation: str, key: str, fingerprint: str, now: datetime
    ) -> EarlierAttempt | None:
        earlier = self._keys.get((owner, operation, key))
        if earlier is None:
            self._keys[(owner, operation, key)] = EarlierAttempt(fingerprint, None)
        return earlier

    async def complete(self, owner: str, operation: str, key: str, resource_id: str) -> None:
        self._keys[(owner, operation, key)] = replace(
            self._keys[(owner, operation, key)], resource_id=resource_id
        )
