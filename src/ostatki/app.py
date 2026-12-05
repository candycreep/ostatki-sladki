"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware

from ostatki.adapters.http import bookings, system
from ostatki.adapters.http.middleware import internal_server_error, request_context
from ostatki.adapters.postgres.db import POOL_MAX_SIZE, create_pool
from ostatki.adapters.storage import PostgresStorage, Storage
from ostatki.config import Settings, get_settings
from ostatki.logging import configure_logging


def create_app(settings: Settings | None = None, storage: Storage | None = None) -> FastAPI:
    """Build the application.

    Settings are an argument rather than a global so that tests can
    build the application with a configuration of their own. Without a
    storage the application works with PostgreSQL at DATABASE_URL; tests of
    the HTTP layer pass a storage in memory and need no database.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.environment)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if storage is not None:
            app.state.storage = storage
            yield
            return
        # At start-up, not at the first request: an unreachable database stops
        # the deployment instead of failing a user
        pool = await create_pool(str(settings.database_url))
        app.state.storage = PostgresStorage(pool)
        structlog.get_logger().info("database_pool_created", max_size=POOL_MAX_SIZE)
        try:
            yield
        finally:
            await pool.close()
            structlog.get_logger().info("database_pool_closed")

    app = FastAPI(
        title="Остатки сладки API",
        version=settings.app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=request_context)
    app.add_exception_handler(500, internal_server_error)
    app.include_router(system.router)
    app.include_router(bookings.router)
    app.add_exception_handler(RequestValidationError, bookings.invalid_body)

    # Handlers receive settings through the dependency mechanism; the
    # instance built here is the one they get.
    app.dependency_overrides.setdefault(get_settings, lambda: settings)

    structlog.get_logger().info(
        "service_started",
        version=settings.app_version,
        environment=settings.environment,
        port=settings.port,
    )
    return app
