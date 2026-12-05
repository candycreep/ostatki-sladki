"""Access tokens: signed JWT, 15 minutes (NFR-02, ADR-0004).

The content is signed, not encrypted: anyone holding the token reads it. So it carries
the account id, the role, the staff member's bakery and the session — nothing else,
no e-mail, no name.
"""

import uuid
from datetime import datetime, timedelta

import jwt

from ostatki.domain.access.errors import TokenExpired, TokenInvalid
from ostatki.domain.access.model import AccountId, Requester, Role

ALGORITHM = "HS256"
_REQUIRED = ["sub", "role", "sid", "typ", "iat", "exp"]


class JwtAccessTokens:
    def __init__(self, secret: str, ttl: timedelta) -> None:
        self._secret = secret
        self._ttl = ttl

    def issue(self, requester: Requester, now: datetime) -> str:
        claims: dict[str, object] = {
            "sub": requester.account_id,
            "role": requester.role.value,
            "sid": requester.session_id,  # the refresh token issued with it: sign-out
            "typ": "access",  # mandatory: a token of another kind must not pass as this one
            "iat": int(now.timestamp()),
            "exp": int((now + self._ttl).timestamp()),
            "jti": str(uuid.uuid4()),  # no revocation list (ADR-0004): it expires instead
        }
        if requester.bakery_id is not None:
            claims["bakery"] = requester.bakery_id
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def read(self, token: str, now: datetime) -> Requester:
        """Four checks: the algorithm from a fixed list (never from the token header),
        the signature, the required claims, the kind. Expiry is compared with the
        clock of the service, so tests can stand at any moment."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],  # 1. listed, so «alg: none» cannot pass
                options={"require": _REQUIRED, "verify_exp": False, "verify_iat": False},  # 2
            )  # signature is verified here
        except jwt.InvalidTokenError as error:
            raise TokenInvalid("the token cannot be trusted") from error
        if claims["typ"] != "access":  # 3. the kind of token
            raise TokenInvalid("not an access token")
        if now.timestamp() >= claims["exp"]:  # 4. the expiry, by our clock
            raise TokenExpired("the access token has expired")
        try:
            role = Role(claims["role"])
        except ValueError as error:
            raise TokenInvalid("unknown role") from error
        return Requester(
            account_id=AccountId(str(claims["sub"])),
            role=role,
            bakery_id=claims.get("bakery"),
            session_id=str(claims["sid"]),
        )
