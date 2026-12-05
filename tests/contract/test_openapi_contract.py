"""The contract and the implementation must not diverge (docs/api/openapi.yaml is first)."""

from pathlib import Path
from typing import Any

import yaml

from ostatki.app import create_app
from ostatki.config import Settings
from ostatki.domain.access.model import AccountKind, Role
from ostatki.domain.booking.model import BookingStatus, OfferStatus
from tests.database import ROOT

IGNORED = {"/health", "/version"}  # service paths: outside the API and its version
METHODS = {"get", "post", "put", "patch", "delete"}


def _contract() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(
        Path(ROOT / "docs/api/openapi.yaml").read_text(encoding="utf-8")
    )
    return loaded


def _generated(settings: Settings) -> dict[str, Any]:
    schema: dict[str, Any] = create_app(settings=settings).openapi()
    return schema


def _operations(spec: dict[str, Any]) -> set[str]:
    return {
        f"{method.upper()} {path}"
        for path, item in spec["paths"].items()
        if path not in IGNORED
        for method in item
        if method in METHODS
    }


def test_no_handler_without_a_contract(settings: Settings) -> None:
    """A handler missing from the contract is a capability nobody promised."""
    assert _operations(_generated(settings)) - _operations(_contract()) == set()


def test_no_contract_without_a_handler(settings: Settings) -> None:
    """A described operation with no handler is a promise that cannot be kept."""
    assert _operations(_contract()) - _operations(_generated(settings)) == set()


def test_service_paths_are_outside_the_contract() -> None:
    assert IGNORED.isdisjoint(_contract()["paths"])


def _resolve(contract: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        target: Any = contract
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def _each_operation(contract: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (f"{method.upper()} {path}", operation)
        for path, item in contract["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    ]


def test_every_protected_operation_declares_401() -> None:
    """Protection by default: an operation without `security: []` needs a token."""
    missing = [
        name
        for name, operation in _each_operation(_contract())
        if operation.get("security") != [] and "401" not in operation.get("responses", {})
    ]
    assert not missing, missing


def test_every_operation_has_examples() -> None:
    """A schema says which fields exist; an example shows a real exchange."""
    contract = _contract()
    missing = []
    for name, operation in _each_operation(contract):
        body = _resolve(contract, operation.get("requestBody", {}))
        for media_type, media in body.get("content", {}).items():
            if not {"example", "examples"} & set(media):
                missing.append(f"{name}: request {media_type}")
        success = {c: r for c, r in operation.get("responses", {}).items() if c.startswith("2")}
        if not success:
            missing.append(f"{name}: no successful response")
        for code, response in success.items():
            for media_type, media in _resolve(contract, response).get("content", {}).items():
                if not {"example", "examples"} & set(media):
                    missing.append(f"{name}: {code} {media_type}")
    assert not missing, missing


def test_request_models_reject_unknown_fields() -> None:
    """additionalProperties: false — mass assignment is closed in the contract too."""
    schemas = _contract()["components"]["schemas"]
    requests = [n for n in schemas if n.startswith("New") or n.endswith(("Request", "Credentials"))]
    assert requests
    assert all(schemas[n].get("additionalProperties") is False for n in requests), requests


def test_names_of_states_and_roles_are_those_of_the_contract() -> None:
    """The strings the client reads and the database stores are part of the contract.

    Found by mutation testing (docs/testing/metrics.md): a state renamed in the domain
    left every unit test green — the tests compare members, not their names.
    """
    schemas = _contract()["components"]["schemas"]

    def values(*path: str) -> list[str]:
        node: Any = schemas
        for step in path:
            node = node[step]
        return list(node["enum"])

    assert [s.value for s in BookingStatus] == values("BookingStatus")
    assert [s.value for s in OfferStatus] == values("Offer", "properties", "status")
    assert [r.value for r in Role] == values("CurrentAccount", "properties", "role")
    assert [k.value for k in AccountKind] == values("Account", "properties", "kind")
