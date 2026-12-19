"""The log is a stream of JSON objects that can be queried by field (NFR-05)."""

import asyncio
import io
import json
import logging
from typing import Any

import pytest
import structlog
from fastapi import Request, Response
from fastapi.testclient import TestClient

from ostatki.adapters.http.middleware import REQUEST_ID_HEADER, request_context
from ostatki.app import create_app
from ostatki.config import Settings
from ostatki.logging import configure_logging
from tests.doubles import memory_storage

REQUIRED_FIELDS = {"timestamp", "level", "event"}


def _records(output: str) -> list[dict[str, Any]]:
    """Parse the captured stream; fails the test if any line is not JSON."""
    return [json.loads(line) for line in output.splitlines() if line.strip()]


@pytest.fixture
def logged_settings(settings: Settings) -> Settings:
    """Same as the test settings, but with info records switched on."""
    return settings.model_copy(update={"log_level": "info"})


def test_every_line_is_a_json_object_with_required_fields(
    logged_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(settings=logged_settings, storage=memory_storage())) as client:
        client.get("/health")
        client.get("/nope")

    records = _records(capsys.readouterr().out)

    assert records
    assert all(record.keys() >= REQUIRED_FIELDS for record in records)


def test_timestamp_is_utc(logged_settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    create_app(settings=logged_settings)

    (record,) = _records(capsys.readouterr().out)

    assert record["event"] == "service_started"
    assert record["timestamp"].endswith("Z")


def test_request_record_carries_the_id_returned_to_the_caller(
    logged_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(settings=logged_settings, storage=memory_storage())) as client:
        response = client.get("/version")

    handled = [r for r in _records(capsys.readouterr().out) if r["event"] == "request_handled"]

    assert handled == [
        {
            "event": "request_handled",
            "level": "info",
            "timestamp": handled[0]["timestamp"],
            "request_id": response.headers[REQUEST_ID_HEADER],
            "method": "GET",
            "path": "/version",
            "status_code": 200,
            "duration_ms": handled[0]["duration_ms"],
        }
    ]


def _request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "scheme": "http",
            "server": ("testserver", 80),
            "path": path,
            "query_string": b"",
            "headers": [],
        }
    )


def test_fields_bound_in_one_request_do_not_leak_into_the_next(
    logged_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two requests handled one after another in the same execution context.

    A handler binds a field for its own records. Without clearing the
    context at the start of the next request, that field would appear in
    the records of a request that has nothing to do with it.
    """
    configure_logging("info", "test")

    async def binds_a_field(request: Request) -> Response:
        structlog.contextvars.bind_contextvars(offer_id="o-1")
        return Response()

    async def plain(request: Request) -> Response:
        return Response()

    async def two_requests() -> None:
        await request_context(_request("/first"), binds_a_field)
        await request_context(_request("/second"), plain)

    asyncio.run(two_requests())

    second = [r for r in _records(capsys.readouterr().out) if r.get("path") == "/second"]
    assert second
    assert "offer_id" not in second[0]


@pytest.mark.parametrize("incoming", ["req-1", None], ids=["provided", "generated"])
def test_failed_request_is_logged_with_its_id(
    logged_settings: Settings, capsys: pytest.CaptureFixture[str], incoming: str | None
) -> None:
    app = create_app(settings=logged_settings, storage=memory_storage())

    async def fails() -> None:
        raise RuntimeError("boom")

    app.add_api_route("/fails", fails)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/fails", headers={REQUEST_ID_HEADER: incoming} if incoming else {})

    failed = [r for r in _records(capsys.readouterr().out) if r["event"] == "request_failed"]

    assert response.status_code == 500
    returned = response.headers[REQUEST_ID_HEADER]
    assert returned
    assert failed[0]["request_id"] == returned
    if incoming:
        assert returned == incoming
    assert failed[0]["level"] == "error"
    assert "RuntimeError: boom" in failed[0]["exception"]


def test_library_records_are_rendered_as_json(
    logged_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Uvicorn logs through the standard library; it must not break the stream."""
    create_app(settings=logged_settings)

    logging.getLogger("uvicorn.error").info("Started server process [%d]", 1)

    records = _records(capsys.readouterr().out)
    assert records[-1]["logger"] == "uvicorn.error"
    assert records[-1]["event"] == "Started server process [1]"
    assert records[-1].keys() >= REQUIRED_FIELDS


def test_database_password_does_not_reach_the_log(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = Settings(
        environment="production",
        log_level="debug",
        broker_url="amqp://localhost:5672/",  # type: ignore[arg-type]
        cache_url="redis://localhost:6379/0",  # type: ignore[arg-type]
        database_url="postgresql://ostatki:s3cr3t-pass@db:5432/ostatki",  # type: ignore[arg-type]
        jwt_secret="test-secret-for-signing-tokens-0123456789",  # type: ignore[arg-type]
    )

    with TestClient(create_app(settings=settings, storage=memory_storage())) as client:
        client.get("/version")

    assert "s3cr3t-pass" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("level", "expected"),
    [("debug", 2), ("info", 1), ("warning", 0)],
    ids=["debug-shows-debug", "info-hides-debug", "warning-hides-info"],
)
def test_level_filters_records(level: str, expected: int) -> None:
    stream = io.StringIO()
    configure_logging(level, "test", stream=stream)  # type: ignore[arg-type]

    structlog.get_logger().debug("probe_debug")
    structlog.get_logger().info("probe_info")

    assert len(_records(stream.getvalue())) == expected


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_development_terminal_gets_human_readable_lines() -> None:
    stream = _Terminal()
    configure_logging("info", "development", stream=stream)

    structlog.get_logger().info("probe")

    with pytest.raises(json.JSONDecodeError):
        json.loads(stream.getvalue())
    assert "probe" in stream.getvalue()


@pytest.mark.parametrize("environment", ["test", "production"])
def test_terminal_outside_development_still_gets_json(environment: str) -> None:
    stream = _Terminal()
    configure_logging("info", environment, stream=stream)  # type: ignore[arg-type]

    structlog.get_logger().info("probe")

    assert json.loads(stream.getvalue())["event"] == "probe"


def test_development_piped_output_stays_json() -> None:
    """`python -m ostatki | jq` and container logs must stay machine-readable."""
    stream = io.StringIO()
    configure_logging("info", "development", stream=stream)

    structlog.get_logger().info("probe")

    assert json.loads(stream.getvalue())["event"] == "probe"
