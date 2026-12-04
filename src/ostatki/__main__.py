"""Entry point: python -m ostatki."""

import uvicorn

from ostatki.config import get_settings


def main() -> None:
    """Validate the settings, then serve the application."""
    settings = get_settings()  # fails fast, before the server starts
    uvicorn.run(
        "ostatki.app:create_app",
        factory=True,
        host="0.0.0.0",  # inside a container the server must accept any address
        port=settings.port,
        log_config=None,  # logging is configured by structlog; no second setup
        access_log=False,  # every request is logged once, by the middleware
    )


if __name__ == "__main__":
    main()
