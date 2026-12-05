"""Errors of the access context."""

from ostatki.domain.errors import DomainError


class InvalidEmail(DomainError):
    """Not an e-mail address."""


class WeakPassword(DomainError):
    """The password is shorter or longer than allowed."""


class EmailTaken(DomainError):
    """An account with this e-mail exists."""


class InvalidCredentials(DomainError):
    """E-mail or password is wrong. One error for both: the answer must not tell
    which addresses are registered."""


class TokenExpired(DomainError):
    """The access token is past its expiry: refresh it."""


class TokenInvalid(DomainError):
    """The token is forged, damaged, of the wrong kind, revoked — or missing."""


class RoleNotAllowed(DomainError):
    """The requester is known, the role is not enough (403, not 401, not 404)."""


class IdempotencyKeyReused(DomainError):
    """The same repeat key came with a different request."""
