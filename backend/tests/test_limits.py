import asyncio

import httpx
import pytest

from app.core.limits import MAX_CLIENTS, ModelSlots, RateLimit, SignInGuard
from conftest import AUTH, TOKEN
from test_research import Script
from test_runs import Gate, events, server, start

pytestmark = pytest.mark.anyio


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_rate_limit_allows_a_burst_then_a_steady_rate():
    clock = Clock()
    limit = RateLimit(60, clock)
    assert [limit.check("a") for _ in range(60)] == [0] * 60
    assert limit.check("a") == 1 and limit.check("b") == 0
    clock.now += 0.5
    assert limit.check("a") == 1
    clock.now += 1
    assert limit.check("a") == 0 and limit.check("a") == 1
    clock.now += 600
    assert [limit.check("a") for _ in range(60)] == [0] * 60
    assert RateLimit(10, clock).check("x") == 0


def test_rate_limit_memory_stays_bounded():
    clock = Clock()
    limit = RateLimit(10, clock)
    for number in range(MAX_CLIENTS):
        limit.check(str(number))
    clock.now += 60
    limit.check("new")
    assert len(limit.buckets) == 1


def test_sign_in_guard_locks_out_then_forgives():
    clock = Clock()
    guard = SignInGuard(3, 900, clock)
    for _ in range(2):
        guard.failed("a")
    assert guard.wait("a") == 0
    guard.failed("a")
    assert guard.wait("a") == 900 and guard.wait("b") == 0
    clock.now += 600
    assert guard.wait("a") == 300
    clock.now += 300
    assert guard.wait("a") == 0
    for number in range(MAX_CLIENTS):
        guard.failed(str(number))
    clock.now += 901
    guard.failed("new")
    assert list(guard.failures) == ["new"]


def test_model_slots_are_returned_after_errors():
    slots = ModelSlots(1)
    with pytest.raises(RuntimeError), slots.hold():
        raise RuntimeError
    with slots.hold():
        with pytest.raises(Exception) as error, slots.hold():
            pass
        assert error.value.code == "run_limit_reached"
    assert slots.used == 0


async def test_requests_over_the_rate_get_429(clean_environment):
    async with server(Script(), rate_limit_per_minute=10) as client:
        assert {(await client.get("/health")).status_code for _ in range(10)} == {200}
        limited = await client.get("/api/v1/runs")
        assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"
        assert 1 <= int(limited.headers["Retry-After"]) <= 6
        assert limited.json()["error"]["request_id"] == limited.headers["X-Request-ID"]
        other = httpx.ASGITransport(app=client._transport.app, client=("10.0.0.2", 1))
        async with httpx.AsyncClient(transport=other, base_url="http://api.test", headers=AUTH) as second:
            assert (await second.get("/api/v1/runs")).status_code == 200


async def test_wrong_tokens_lock_out_token_checks_but_not_sessions(clean_environment):
    async with server(Script(), sign_in_attempts=3) as client:
        client.headers.pop("Authorization")
        for _ in range(5):
            assert (await client.get("/api/v1/runs")).status_code == 401  # No credential is not a guess.
        assert (await client.post("/api/v1/session", json={"token": TOKEN})).status_code == 204
        for attempt in [{"json": {"token": "wrong"}}] * 2:
            assert (await client.post("/api/v1/session", **attempt)).json()["error"]["code"] == "invalid_token"
        wrong_bearer = await client.get("/api/v1/tools", headers={"Authorization": "Bearer wrong"})
        assert wrong_bearer.status_code == 401
        for request in [client.post("/api/v1/session", json={"token": TOKEN}),
                        client.get("/api/v1/tools", headers=AUTH)]:
            locked = await request
            assert locked.status_code == 429 and locked.json()["error"]["code"] == "too_many_attempts"
            assert 899 <= int(locked.headers["Retry-After"]) <= 900
        # The session cookie set before the lockout still works.
        assert (await client.get("/api/v1/tools")).status_code == 200
        other = httpx.ASGITransport(app=client._transport.app, client=("10.0.0.2", 1))
        async with httpx.AsyncClient(transport=other, base_url="http://api.test", headers=AUTH) as second:
            assert (await second.get("/api/v1/tools")).status_code == 200


async def test_model_routes_share_one_slot_with_saved_runs(clean_environment):
    gate = Gate()
    async with server(gate) as client:
        run_id = await start(client)
        await asyncio.wait_for(gate.entered.wait(), 2)
        for path in ["/api/v1/agents/run", "/api/v1/workflows/run", "/api/v1/workflows/supervised/run",
                     "/api/v1/workflows/research/run", "/api/v1/workflows/research/stream", "/api/v1/runs"]:
            busy = await client.post(path, json={"objective": "Second"})
            assert busy.status_code == 409 and busy.json()["error"]["code"] == "run_limit_reached", path
        await client.post(f"/api/v1/runs/{run_id}/cancel", json={})
        gate.open.set()
        assert client.manager.slots.used == 0
        stream = await client.post("/api/v1/workflows/research/stream", json={"objective": "Calculate"})
        assert stream.status_code == 200 and "run_completed" in stream.text
        assert client.manager.slots.used == 0
        assert (await events(client, await start(client)))[-1]["type"] == "run_completed"


async def test_failed_model_requests_return_their_slot(clean_environment):
    def broken(request):
        raise httpx.ConnectError("down")

    async with server(broken) as client:
        for _ in range(2):
            failed = await client.post("/api/v1/workflows/research/run", json={"objective": "Calculate"})
            assert failed.json()["error"]["code"] == "provider_unavailable"
        assert client.manager.slots.used == 0
