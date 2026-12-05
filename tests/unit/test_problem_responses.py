"""Translate a single domain or framework failure into its public API response."""

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from ostatki.adapters.http.problems import register_problem_handlers
from ostatki.domain.access.errors import TokenInvalid
from ostatki.domain.booking.errors import (
    BlankContents,
    BlankTitle,
    InvalidOfferFields,
    NotEnoughBundles,
)
from ostatki.domain.errors import DomainError


@pytest.mark.parametrize(
    ("error", "status", "slug"),
    [
        (NotEnoughBundles(0), 409, "bundles-sold-out"),
        (NotEnoughBundles(2), 409, "not-enough-bundles"),
        (TokenInvalid("expired session"), 401, "unauthorized"),
        (BlankTitle("empty"), 422, "validation-failed"),
        (
            InvalidOfferFields((BlankTitle("empty"), BlankContents("empty"))),
            422,
            "validation-failed",
        ),
        (DomainError("private detail"), 500, "internal-error"),
    ],
)
def test_exception_has_the_contract_shape(error: DomainError, status: int, slug: str) -> None:
    app = FastAPI()
    register_problem_handlers(app)

    @app.get("/probe")
    async def fail() -> None:
        raise error

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/probe")
    assert response.status_code == status
    body = response.json()
    assert body["type"].endswith("/" + slug)
    assert body["instance"] == "/probe"
    if isinstance(error, NotEnoughBundles):
        assert body["available"] == error.available
    if isinstance(error, InvalidOfferFields):
        assert [entry["field"] for entry in body["errors"]] == ["title", "contents"]
    if status == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert "private detail" not in response.text


def test_validation_names_the_header_and_the_body_separately() -> None:
    app = FastAPI()
    register_problem_handlers(app)

    @app.post("/probe")
    async def accept(body: dict[str, str], x_count: int = Header()) -> None:
        pass

    with TestClient(app) as client:
        invalid = client.post("/probe", json={}, headers={"X-Count": "x"})
        malformed = client.post("/probe", content="{", headers={"Content-Type": "application/json"})
        wrong_method = client.get("/probe")
    assert invalid.json()["errors"][0]["field"] == "X-Count"
    assert malformed.json()["errors"][0]["field"] == "body"
    assert wrong_method.status_code == 405
    assert wrong_method.json()["type"].endswith("/http-405")
