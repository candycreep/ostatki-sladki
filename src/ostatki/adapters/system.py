"""Real time, identifiers and pickup codes."""

import secrets
import uuid
from datetime import UTC, datetime

from ostatki.domain.booking.model import PICKUP_CODE_ALPHABET, PICKUP_CODE_LENGTH, PickupCode


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def next_id(self) -> str:
        return str(uuid.uuid4())


class SecretPickupCodes:
    """Codes from a cryptographically strong source: a guessable code is a stolen bundle."""

    def next_code(self) -> PickupCode:
        return PickupCode(
            "".join(secrets.choice(PICKUP_CODE_ALPHABET) for _ in range(PICKUP_CODE_LENGTH))
        )
