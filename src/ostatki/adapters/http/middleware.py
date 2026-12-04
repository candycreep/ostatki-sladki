"""Request-scoped logging context."""

import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import Request, Response
from starlette.responses import PlainTextResponse

REQUEST_ID_HEADER = "X-Request-Id"


async def request_context(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Bind a request id to the logging context and log the outcome.

    An id that came with the request is reused, so that one identifier
    follows the call through several services. The id is returned in the
    response header: a buyer reporting a problem can name it.
    """
    request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
    request.state.request_id = request_id  # for handlers and error responses

    # Context lives in context variables: without clearing, fields of the
    # previous request would leak into this one.
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
    )

    logger = structlog.get_logger()
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_failed", duration_ms=_elapsed_ms(started))
        raise

    logger.info(
        "request_handled",
        status_code=response.status_code,
        duration_ms=_elapsed_ms(started),
    )
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


async def internal_server_error(request: Request, exc: Exception) -> Response:
    """The server creates this response outside the request middleware."""
    request_id = getattr(request.state, "request_id", None)
    return PlainTextResponse(
        "Internal Server Error",
        status_code=500,
        headers={REQUEST_ID_HEADER: request_id} if request_id else None,
    )


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
