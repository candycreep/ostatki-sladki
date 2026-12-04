"""Send the same requests to the pre-refactoring code and to the current one; compare answers.

A one-off check of lab 3B (docs/refactoring-notes.md, «Что не изменилось»): the
original module is taken from commit d746c23, mounted on a bare FastAPI app and
compared with the current application request by request. Random fields (ids,
pickup codes) are left out of the comparison.

    uv run python scripts/compare_with_baseline.py

Prints every difference and the totals; exit code 1 if anything differs.
"""

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ostatki.app import create_app
from ostatki.config import Settings

BASELINE = "d746c23:src/ostatki/adapters/http/bookings.py"
RANDOM_FIELDS = {"id", "pickup_code", "offer_id", "booking_id"}

OFFER: dict[str, Any] = {
    "title": "Набор",
    "contents": "хлеб",
    "regular_price_kopecks": 36000,
    "reduced_price_kopecks": 15000,
    "bundle_count": 4,
    "pickup_starts_at": "2030-10-14T19:00:00+06:00",
    "pickup_ends_at": "2030-10-14T20:30:00+06:00",
}
# One bad field at a time: each value breaks exactly one rule of publication
OFFER_VARIANTS: dict[str, list[Any]] = {
    "title": ["", "  ", 5, None, "Ок"],
    "contents": ["", "x"],
    "regular_price_kopecks": [0, 15000, 36000, "1", 1.5],
    "reduced_price_kopecks": [-1, 0, 15000, 36000, 40000, True],
    "bundle_count": [0, 1, 50, 51, "6", 2.0],
    "pickup_starts_at": [
        "2030-10-14T19:00:00",
        "x",
        5,
        "2030-10-14T19:00:00Z",
        "2020-10-14T19:00:00+06:00",
        "2030-10-14T23:00:00+06:00",
    ],
    "pickup_ends_at": [
        "2030-10-14T19:14:00+06:00",
        "2030-10-14T23:00:00+06:00",
        "2030-10-15T00:30:00+06:00",
        "2030-10-14T20:30:00Z",
        None,
    ],
}
# Bookings against one offer of 5 bundles, in this order: until it runs out, then bad input
BOOKINGS: list[tuple[str, Any]] = [
    ("u1", 2),
    ("u1", 1),
    ("u2", 4),
    ("u2", 3),
    ("u3", 3),
    ("u3", 1),
    ("u4", 1),
    ("u5", 1),
    ("u6", 0),
    ("u6", -1),
    ("u6", 1.5),
    ("u6", "2"),
    ("u6", True),
    ("u6", None),
    ("", 1),
]
EDGE_BODIES: list[Any] = [
    {"offer_id": "nope", "buyer_id": "x", "bundle_count": 1},
    {"offer_id": "nope", "buyer_id": "x", "bundle_count": 4},
    {"buyer_id": "x", "bundle_count": 1},
    {"bundle_count": 1},
    [],
    "x",
]


def _baseline_app() -> FastAPI:
    source = subprocess.run(
        ["git", "show", BASELINE], check=True, capture_output=True, text=True
    ).stdout
    path = Path(tempfile.mkdtemp()) / "baseline_bookings.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("baseline_bookings", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = FastAPI()
    app.include_router(module.router)
    return app


def _strip(body: Any) -> Any:
    if isinstance(body, dict):
        return {k: _strip(v) for k, v in body.items() if k not in RANDOM_FIELDS}
    if isinstance(body, list):
        return [_strip(v) for v in body]
    return body


def main() -> int:
    current = create_app(
        Settings.model_validate(
            {
                "environment": "test",
                "log_level": "error",
                "database_url": "postgresql://t:t@localhost/t",
            }
        )
    )
    cases = differences = 0

    def compare(label: str, old: Any, new: Any) -> None:
        nonlocal cases, differences
        cases += 1
        before = (old.status_code, _strip(old.json()))
        after = (new.status_code, _strip(new.json()))
        if before != after:
            differences += 1
            print(f"DIFF {label}\n  before: {before}\n  after:  {after}")

    with TestClient(_baseline_app()) as old, TestClient(current) as new:
        bodies = [OFFER]
        bodies += [{**OFFER, k: v} for k, values in OFFER_VARIANTS.items() for v in values]
        bodies += [{k: v for k, v in OFFER.items() if k != dropped} for dropped in OFFER]
        bodies.extend(
            [
                {**OFFER, "title": "  ", "bundle_count": "6"},
                {**OFFER, "contents": "", "regular_price_kopecks": False},
                {**OFFER, "bundle_count": 51, "pickup_starts_at": "x"},
                {**OFFER, "reduced_price_kopecks": 0, "pickup_ends_at": None},
                {**OFFER, "reduced_price_kopecks": 0, "bundle_count": "6"},
            ]
        )
        for body in bodies:
            compare(
                f"publish {body}",
                old.post("/bakeries/k/offers", json=body),
                new.post("/bakeries/k/offers", json=body),
            )

        not_objects: list[Any] = [[], "x"]
        for shape in not_objects:
            compare(
                f"publish {shape!r}",
                old.post("/bakeries/k/offers", json=shape),
                new.post("/bakeries/k/offers", json=shape),
            )

        five = {**OFFER, "bundle_count": 5}
        old_offer = old.post("/bakeries/k/offers", json=five).json()["id"]
        new_offer = new.post("/bakeries/k/offers", json=five).json()["id"]
        for buyer, count in BOOKINGS:
            compare(
                f"book {buyer!r} × {count!r}",
                old.post(
                    "/bookings",
                    json={"offer_id": old_offer, "buyer_id": buyer, "bundle_count": count},
                ),
                new.post(
                    "/bookings",
                    json={"offer_id": new_offer, "buyer_id": buyer, "bundle_count": count},
                ),
            )
        for body in EDGE_BODIES:
            compare(
                f"book {body!r}", old.post("/bookings", json=body), new.post("/bookings", json=body)
            )
        compare("get unknown offer", old.get("/offers/nope"), new.get("/offers/nope"))
        compare(
            "get offer after bookings",
            old.get(f"/offers/{old_offer}"),
            new.get(f"/offers/{new_offer}"),
        )

    print(f"cases: {cases}, differences: {differences}")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
