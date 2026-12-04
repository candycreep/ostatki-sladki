"""Application factory."""

import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware

from ostatki.adapters.http import bookings, system
from ostatki.adapters.http.dependencies import Storage
from ostatki.adapters.http.middleware import internal_server_error, request_context
from ostatki.config import Settings, get_settings
from ostatki.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    Settings are an argument rather than a global so that tests can
    build the application with a configuration of their own.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.environment)

    app = FastAPI(
        title="Остатки сладки API",
        version=settings.app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=request_context)
    app.add_exception_handler(500, internal_server_error)
    app.include_router(system.router)
    app.include_router(bookings.router)
    app.add_exception_handler(RequestValidationError, bookings.invalid_body)
    app.state.storage = Storage()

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
