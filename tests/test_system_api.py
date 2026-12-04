"""System endpoints behaviour."""

from fastapi.testclient import TestClient

from ostatki.adapters.http.middleware import REQUEST_ID_HEADER
from ostatki.app import create_app
from ostatki.config import Settings
from tests.doubles import memory_storage


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_does_not_depend_on_the_database(client: TestClient) -> None:
    """Liveness must answer although no database is reachable in tests.

    The test settings point at localhost:5432, where nothing listens.
    When the service starts talking to the database (lab 4A), this test
    keeps a database call out of /health.
    """
    assert client.get("/health").status_code == 200


def test_version_reports_configured_version(client: TestClient) -> None:
    response = client.get("/version")

    assert response.status_code == 200
    assert response.json() == {"version": "0.0.0-test", "environment": "test"}


def test_request_id_is_returned(client: TestClient) -> None:
    response = client.get("/health")

    assert response.headers[REQUEST_ID_HEADER]


def test_every_request_gets_its_own_id(client: TestClient) -> None:
    first = client.get("/health").headers[REQUEST_ID_HEADER]

    second = client.get("/health").headers[REQUEST_ID_HEADER]

    assert first != second


def test_incoming_request_id_is_preserved(client: TestClient) -> None:
    """A request id coming from a caller must be reused, not replaced."""
    given = "11111111-2222-3333-4444-555555555555"

    response = client.get("/health", headers={REQUEST_ID_HEADER: given})

    assert response.headers[REQUEST_ID_HEADER] == given


def test_unknown_path_returns_404(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.headers[REQUEST_ID_HEADER]


def test_generated_description_is_closed_outside_development(client: TestClient) -> None:
    """Least surface (lab 2V): the contract is docs/api/openapi.yaml; the generated
    description and /docs are open only in development."""
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404


def test_generated_description_is_open_in_development(settings: Settings) -> None:
    development = settings.model_copy(update={"environment": "development"})
    with TestClient(create_app(settings=development, storage=memory_storage())) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert {"/health", "/version"} <= set(response.json()["paths"])
