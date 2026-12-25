"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import structlog
from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware

from ostatki.adapters.http import api_access, api_bakery, api_bookings, api_offers, system
from ostatki.adapters.http.middleware import request_context
from ostatki.adapters.http.problems import register_problem_handlers
from ostatki.adapters.http.protection import SlidingWindow, protect
from ostatki.adapters.places import NominatimPlaces, UnconfiguredPlaces
from ostatki.adapters.postgres.db import POOL_MAX_SIZE, create_pool
from ostatki.adapters.rabbit import RabbitPublisher
from ostatki.adapters.security.passwords import Argon2Passwords
from ostatki.adapters.security.tokens import JwtAccessTokens
from ostatki.adapters.storage import PostgresStorage, Storage
from ostatki.adapters.valkey import ValkeyCatalog, connect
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
        if settings.environment != "test":
            client = connect(str(settings.cache_url))
            bus = RabbitPublisher(str(settings.broker_url))
            app.state.catalog_cache = ValkeyCatalog(client)
            app.state.bus = bus
        structlog.get_logger().info("database_pool_created", max_size=POOL_MAX_SIZE)
        try:
            yield
        finally:
            if settings.environment != "test":
                await bus.close()
                await client.aclose()
            await pool.close()
            structlog.get_logger().info("database_pool_closed")

    # The generated description is open only in development: least surface (lab 2V).
    # The contract is docs/api/openapi.yaml; the generated one serves to check it.
    development = settings.environment == "development"
    app = FastAPI(
        title="Остатки сладки API",
        version=settings.app_version,
        docs_url="/docs" if development else None,
        redoc_url=None,
        openapi_url="/openapi.json" if development else None,
        lifespan=lifespan,
    )
    app.state.bus = None
    app.state.catalog_cache = None
    app.state.cache_ttl = settings.cache_ttl_seconds
    protect(app, settings)
    app.add_middleware(BaseHTTPMiddleware, dispatch=request_context)
    register_problem_handlers(app)
    app.include_router(system.router)
    for router in (api_access, api_offers, api_bookings, api_bakery):
        app.include_router(router.router)

    app.state.passwords = Argon2Passwords()
    app.state.access_tokens = JwtAccessTokens(
        settings.jwt_secret.get_secret_value(),
        timedelta(minutes=settings.access_token_ttl_minutes),
    )
    app.state.places = (
        NominatimPlaces(str(settings.geocoder_url))
        if settings.geocoder_url
        else UnconfiguredPlaces()
    )
    app.state.limiters = {
        "sign_in": SlidingWindow(limit=5, window_seconds=60),  # against password guessing
        "registration": SlidingWindow(limit=5, window_seconds=60),
        "pickup_code": SlidingWindow(limit=10, window_seconds=60),  # NFR-03
    }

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
