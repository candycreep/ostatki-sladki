"""Structured logging setup."""

import logging
import sys
from typing import TextIO

import structlog

from ostatki.config import Environment, LogLevel

_LEVELS: dict[LogLevel, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def configure_logging(
    level: LogLevel,
    environment: Environment,
    stream: TextIO | None = None,
) -> None:
    """Configure structlog and the standard library logging for the whole process.

    Every record — the service's own and those of libraries such as Uvicorn —
    goes to one stream through one renderer. Outside development it is
    one JSON object per line so that the log can be queried by field.
    In development a human-readable renderer is used, but only when a
    person is actually reading: if the output is piped or collected by
    a container runtime, it stays JSON.
    """
    stream = stream or sys.stdout
    numeric_level = _LEVELS[level]

    # Order matters: each processor works on the result of the previous one.
    shared: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,  # request_id and other bound fields
        structlog.processors.add_log_level,  # "level"
        structlog.processors.TimeStamper(fmt="iso", utc=True),  # "timestamp", UTC
    ]

    renderer: structlog.typing.Processor
    if environment == "development" and stream.isatty():
        renderer = structlog.dev.ConsoleRenderer(colors=True)
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            *shared,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,  # always last: turns the event into a line
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(stream),
        cache_logger_on_first_use=False,
    )

    # Records of the standard library (Uvicorn, asyncio) pass through the
    # same processors, so the stream does not mix two formats.
    handler = _StructuredHandler(stream)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=[*shared, structlog.stdlib.add_logger_name],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    for previous in [h for h in root.handlers if isinstance(h, _StructuredHandler)]:
        root.removeHandler(previous)  # reconfiguration replaces ours, keeps others
    root.addHandler(handler)
    root.setLevel(numeric_level)


class _StructuredHandler(logging.StreamHandler[TextIO]):
    """The handler installed by configure_logging; marked to be replaceable."""
