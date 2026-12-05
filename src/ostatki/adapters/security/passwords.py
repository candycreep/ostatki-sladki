"""Passwords: Argon2id only (ADR-0004). Plain passwords are never stored or logged."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


class Argon2Passwords:
    """Argon2id with the library's recommended cost: slow and memory-hungry on purpose,
    so that a leaked hash cannot be brute-forced cheaply — unlike SHA-256 or MD5."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()
        # Verified when there is no account: both branches cost one Argon2id run,
        # so the time of the answer does not tell which e-mails are registered
        self._dummy_hash = self._hasher.hash("never-matches-any-password")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, stored_hash: str | None, password: str) -> bool:
        try:
            self._hasher.verify(stored_hash or self._dummy_hash, password)
        except (VerificationError, InvalidHashError):
            return False
        return stored_hash is not None
