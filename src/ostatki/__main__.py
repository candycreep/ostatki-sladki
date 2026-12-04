"""Entry point: python -m ostatki."""

import structlog
import uvicorn
from pydantic import ValidationError

from ostatki.config import Settings, get_settings
from ostatki.logging import configure_logging


def main() -> None:
    """Validate the settings, then serve the application."""
    settings = _settings_or_exit()
    uvicorn.run(
        "ostatki.app:create_app",
        factory=True,
        host="0.0.0.0",  # inside a container the server must accept any address
        port=settings.port,
        log_config=None,  # logging is configured by structlog; no second setup
        access_log=False,  # every request is logged once, by the middleware
    )


def _settings_or_exit() -> Settings:
    """Fail fast with the names of the broken settings, never their values.

    The default message of the validation error quotes the input, and the
    input of DATABASE_URL contains a password: it must not reach the log.
    """
    try:
        return get_settings()
    except ValidationError as error:
        configure_logging("error", "production")  # settings are unknown: plain JSON
        structlog.get_logger().error(
            "settings_invalid",
            error=type(error).__name__,
            problems=[
                {
                    "field": ".".join(str(part) for part in problem["loc"]),
                    "type": problem["type"],
                    "message": problem["msg"],
                }
                for problem in error.errors(include_url=False, include_input=False)
            ],
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
