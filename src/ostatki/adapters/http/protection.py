"""Who is asking, how often, and the headers of every answer."""

import math
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ostatki.adapters.http.problems import TooManyRequests
from ostatki.adapters.security.tokens import JwtAccessTokens
from ostatki.adapters.system import SystemClock
from ostatki.config import Settings
from ostatki.domain.access.errors import TokenInvalid
from ostatki.domain.access.model import Requester

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",  # the browser does not guess the content type
    "X-Frame-Options": "DENY",  # no embedding in a frame of another site
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # answers with personal data are not cached
}

_bearer = HTTPBearer(auto_error=False)


async def current_requester(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Requester:
    """Protection by default: an operation that names this dependency needs a token."""
    if credentials is None:
        raise TokenInvalid("no access token")
    tokens: JwtAccessTokens = request.app.state.access_tokens
    return tokens.read(credentials.credentials, SystemClock().now())


Authenticated = Annotated[Requester, Depends(current_requester)]


class SlidingWindow:
    """Requests per key in the last `window` seconds. In memory of one process: the
    full version with a shared store is a topic of lab 7."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            raise TooManyRequests(retry_after=max(1, math.ceil(hits[0] + self._window - now)))
        hits.append(now)


def by_source(limiter_name: str) -> Callable[[Request], Awaitable[None]]:
    """Limit per client address — before sign-in there is nothing else to count by."""

    async def check(request: Request) -> None:
        source = request.client.host if request.client else "unknown"
        request.app.state.limiters[limiter_name].hit(source)

    return check


def protect(app: FastAPI, settings: Settings) -> None:
    @app.middleware("http")
    async def _headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    # For the browser application of lab 8. A list of origins, not "*"; only the
    # methods and headers the contract uses — extended together with openapi.yaml
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["Location", "Retry-After", "X-Request-Id"],
        max_age=600,
    )
