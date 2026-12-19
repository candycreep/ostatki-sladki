"""Fault injection on a disposable Compose stack with loopback-only development ports."""

import os
import subprocess
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from redis import Redis

from tests.api_helpers import KOLOSOK, PASSWORDS, offer_body
from tests.database import ROOT

PROJECT = os.environ.get("ASYNC_TEST_PROJECT", "")
pytestmark = pytest.mark.skipif(not PROJECT, reason="requires an isolated async test project")


def compose(*args: str) -> str:
    # Never stop a developer's default environment.
    if not PROJECT.startswith("sladki6-qa"):
        raise ValueError("use a dedicated sladki6-qa... project")
    return subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            PROJECT,
            "-f",
            "compose.yaml",
            "-f",
            "compose.local.yaml",
            *args,
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=100,
    ).stdout


def wait_for(condition: Callable[[], bool], timeout: int = 35) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if condition():
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    pytest.fail(f"condition did not become true in {timeout} seconds")


def test_async_failure_matrix() -> None:
    base = "http://127.0.0.1:8080"
    cache = Redis(host="127.0.0.1", socket_timeout=2)
    with httpx.Client(base_url=base, timeout=10) as api:

        def token(email: str) -> dict[str, str]:
            pair = api.post("/v1/auth/tokens", json={"email": email, "password": PASSWORDS[email]})
            return {"Authorization": "Bearer " + pair.raise_for_status().json()["access_token"]}

        def mail() -> list[dict[str, Any]]:
            items: list[dict[str, Any]] = (
                httpx.get("http://127.0.0.1:8025/api/v1/messages")
                .raise_for_status()
                .json()["messages"]
            )
            return items

        def depth(name: str) -> int:
            output = compose(
                "exec", "-T", "broker", "rabbitmqctl", "-q", "list_queues", "name", "messages_ready"
            )
            return int(
                next(row.split()[1] for row in output.splitlines() if row.startswith(name + "\t"))
            )

        def reserve() -> str:
            response = api.post(f"/v1/bakeries/{KOLOSOK}/offers", headers=admin, json=offer_body())
            assert response.status_code == 201, response.text
            offer_id = response.json()["id"]
            booking = api.post(
                "/v1/bookings", headers=buyer, json={"offer_id": offer_id, "bundle_count": 1}
            )
            assert booking.status_code == 201, booking.text
            return str(booking.json()["id"])

        nearby = "/v1/offers?lat=54.985&lon=73.367"
        admin = token("admin@kolosok.example.com")
        buyer = token("buyer1@example.com")
        before = len(mail())
        compose("stop", "worker")
        first = reserve()
        assert depth("ostatki.notifications") >= 1
        assert api.get(nearby).status_code == 200
        generation = cache.get("nearby:generation")
        compose("start", "worker")
        wait_for(lambda: len(mail()) > before)
        wait_for(lambda: cache.get("nearby:generation") != generation)
        print("Backlog drained, notification received, old cache generation invalidated")

        reason = "Остаток списан"
        response = api.post(
            f"/v1/bakeries/{KOLOSOK}/bookings/{first}/cancellation",
            json={"reason": reason},
            headers=admin,
        )
        assert response.status_code == 201, response.text
        wait_for(lambda: len(mail()) >= before + 2)
        latest = mail()[0]
        text = httpx.get("http://127.0.0.1:8025/api/v1/message/" + latest["ID"]).json()["Text"]
        assert reason in text and first in text

        second = reserve()
        wait_for(lambda: len(mail()) >= before + 3)
        generation = cache.get("nearby:generation")
        assert api.post(f"/v1/bookings/{second}/cancellation", headers=buyer).status_code == 201
        wait_for(lambda: cache.get("nearby:generation") != generation)
        wait_for(lambda: "event_kind_not_notified" in compose("logs", "worker"))
        assert len(mail()) == before + 3
        print("Bakery reason delivered, buyer cancellation silent")

        compose("stop", "cache")
        assert api.get(nearby).status_code == 200
        compose("up", "-d", "--wait", "cache")
        compose("stop", "mailpit")
        reserve()
        wait_for(lambda: depth("ostatki.notifications.dead") == 1)
        assert depth("ostatki.invalidate.dead") == 0
        compose("start", "mailpit")
        print("Cache outage -> 200, SMTP outage -> notification dead letter only")

        compose("stop", "broker")
        compose("restart", "api")
        wait_for(lambda: api.get("/health").status_code == 200)
        reserve()
        assert "event_publish_failed" in compose("logs", "api")
        compose("up", "-d", "--wait", "broker")
        print("API started and booking committed while broker was down")

        compose("stop", "db")
        failed = api.get("/v1/bookings", headers=buyer)
        assert failed.status_code == 503, failed.text
        assert failed.json()["type"].endswith("/database-unavailable")
        assert failed.json()["request_id"] == failed.headers["X-Request-Id"]
        compose("up", "-d", "--wait", "db")
        wait_for(lambda: api.get("/v1/bookings", headers=buyer).status_code == 200)
        print("Database outage -> 503, recovered after restart")
