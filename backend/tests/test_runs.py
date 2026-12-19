import asyncio
import io
import logging
import sqlite3
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import httpx
import pytest

from app.api.routes import get_provider
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.main import create_app
from app.providers.ollama import OllamaProvider
from app.storage.runs import RunStore
from conftest import AUTH
from test_research import Script
from test_stream import parse

pytestmark = pytest.mark.anyio
PATH = "/api/v1/runs"


@pytest.fixture
def logs():
    """Collect formatted application logs. The shared handler may hold another test's stderr."""
    handler = logging.StreamHandler(io.StringIO())
    handler.setFormatter(JsonFormatter())
    logging.getLogger("orchiraa").addHandler(handler)
    yield handler.stream
    logging.getLogger("orchiraa").removeHandler(handler)


class Gate:
    """Holds model calls until the test opens it, and records cancellation."""

    def __init__(self):
        self.script = Script()
        self.entered, self.open, self.cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def __call__(self, request):
        self.entered.set()
        try:
            await self.open.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        return self.script(request)


@asynccontextmanager
async def server(handler, **config):
    """Run the application with its real lifespan and saved-run database."""
    settings = Settings(_env_file=None, model="test", **config)
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://ollama.test") as upstream:
        app.dependency_overrides[get_provider] = lambda: OllamaProvider(upstream, settings)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test", headers=AUTH) as client:
                client.manager = app.state.runs
                yield client


async def start(client, objective="Calculate", **fields):
    response = await client.post(PATH, json={"objective": objective, **fields})
    assert response.status_code == 202, response.text
    assert response.json()["run_id"] == response.headers["X-Request-ID"]
    return response.json()["run_id"]


async def events(client, run_id, after=0):
    response = await client.get(f"{PATH}/{run_id}/events", params={"after": after})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    return parse(response.text)


async def test_run_is_saved_and_replayed_after_restart(clean_environment):
    async with server(Script()) as client:
        run_id = await start(client, max_tasks=1)
        seen = await events(client, run_id)
        assert [e["sequence"] for e in seen] == list(range(1, len(seen) + 1))
        assert seen[0]["type"] == "run_started" and seen[-1]["type"] == "run_completed"
        assert {e["execution_id"] for e in seen} == {run_id} == {seen[-1]["result"]["execution_id"]}
    async with server(Script()) as client:
        assert await events(client, run_id) == seen
        assert await events(client, run_id, after=seen[-2]["sequence"]) == seen[-1:]
        assert await events(client, run_id, after=seen[-1]["sequence"]) == []
        run = (await client.get(f"{PATH}/{run_id}")).json()
        assert run["status"] == "completed" and run["objective"] == "Calculate" and run["max_tasks"] == 1
        assert run["created_at"] <= run["finished_at"]
        assert (await client.get(PATH)).json()["runs"] == [run]


async def test_reader_can_leave_and_rejoin_without_stopping_the_run(clean_environment):
    gate = Gate()
    async with server(gate) as client:
        run_id = await start(client)
        first = client.manager.follow(UUID(run_id), 0, heartbeat=0.05)
        assert "run_started" in await anext(first) and "step_started" in await anext(first)
        assert await anext(first) == ": keep-alive\n\n"
        await first.aclose()
        second = asyncio.create_task(events(client, run_id, after=2))
        third = asyncio.create_task(events(client, run_id))
        await asyncio.wait_for(gate.entered.wait(), 2)
        assert not gate.cancelled.is_set()
        gate.open.set()
        rest, everything = await asyncio.wait_for(asyncio.gather(second, third), 5)
    assert everything[2:] == rest and rest[-1]["type"] == "run_completed"


async def test_cancel_stops_the_model_call_and_frees_the_slot(clean_environment):
    gate = Gate()
    async with server(gate) as client:
        run_id = await start(client)
        reader = asyncio.create_task(events(client, run_id))
        await asyncio.wait_for(gate.entered.wait(), 2)
        refused = await client.post(PATH, json={"objective": "Second"})
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "run_limit_reached"
        cancelled = await client.post(f"{PATH}/{run_id}/cancel", json={})
        assert cancelled.json()["status"] == "cancelled" and gate.cancelled.is_set()
        assert (await asyncio.wait_for(reader, 2))[-1]["type"] == "run_cancelled"
        again = await client.post(f"{PATH}/{run_id}/cancel", json={})
        assert again.json() == cancelled.json()
        gate.open.set()
        other = await start(client, "Second")
        assert (await events(client, other))[-1]["type"] == "run_completed"
        assert [r["objective"] for r in (await client.get(PATH)).json()["runs"]] == ["Second", "Calculate"]


async def test_cancel_before_the_first_step(clean_environment):
    async with server(Gate()) as client:
        from app.schemas.studio import SavedRunRequest
        run_id = uuid4()
        client.manager.start(run_id, SavedRunRequest(objective="Test"), None)
        assert (await client.manager.cancel(run_id)).status == "cancelled"
        assert [e["type"] for e in await events(client, run_id)] == ["run_cancelled"]


async def test_shutdown_marks_an_active_run_as_interrupted(clean_environment):
    gate = Gate()
    async with server(gate) as client:
        run_id = await start(client)
        await asyncio.wait_for(gate.entered.wait(), 2)
    assert gate.cancelled.is_set()
    async with server(Script()) as client:
        assert (await client.get(f"{PATH}/{run_id}")).json()["status"] == "interrupted"
        assert (await events(client, run_id))[-1]["error"]["code"] == "run_interrupted"
        assert (await events(client, await start(client)))[-1]["type"] == "run_completed"


async def test_startup_closes_runs_left_by_a_crash(clean_environment):
    settings = Settings(_env_file=None, model="test")
    store = RunStore(settings.database_path, 10)
    run_id = uuid4()
    store.create(run_id, "Lost", None)
    store.close()
    async with server(Script()) as client:
        run = (await client.get(f"{PATH}/{run_id}")).json()
        assert run["status"] == "interrupted" and run["finished_at"]
        last = (await events(client, run_id))[-1]
        assert last["type"] == "run_failed" and last["sequence"] == 1 and last["error"]["request_id"] == str(run_id)


async def test_failed_run_is_saved_and_private_text_stays_out_of_logs(clean_environment, logs):
    def broken(request):
        raise httpx.ConnectError("private upstream error")

    async with server(broken) as client:
        run_id = await start(client, "private question")
        seen = await events(client, run_id)
        assert seen[-1]["error"]["code"] == "provider_unavailable"
        assert seen[-1]["error"]["request_id"] == run_id
        assert (await client.get(f"{PATH}/{run_id}")).json()["status"] == "failed"
    assert "research.failed" in logs.getvalue() and "private" not in logs.getvalue()


async def test_storage_failure_releases_the_slot(clean_environment, monkeypatch, logs):
    async with server(Script()) as client:
        original = client.manager.store.append

        def full(event, status):
            raise sqlite3.OperationalError("private path is full")

        monkeypatch.setattr(client.manager.store, "append", full)
        run_id = await start(client)
        assert await asyncio.wait_for(events(client, run_id), 2) == []
        monkeypatch.setattr(client.manager.store, "append", original)
        assert (await events(client, await start(client)))[-1]["type"] == "run_completed"
    logged = logs.getvalue()
    assert "run.storage_failed" in logged and "private" not in logged


async def test_oldest_finished_runs_are_removed(clean_environment):
    async with server(Script(), runs_max_saved=2) as client:
        ids = []
        for number in range(3):
            ids.append(await start(client, f"Run {number}"))
            await events(client, ids[-1])
        assert [r["run_id"] for r in (await client.get(PATH)).json()["runs"]] == ids[:0:-1]
        assert len((await client.get(PATH, params={"limit": 1})).json()["runs"]) == 1
        assert client.manager.store.events(UUID(ids[0]), 0) == []
        missing = await client.get(f"{PATH}/{ids[0]}/events")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "run_not_found"


async def test_invalid_requests(clean_environment):
    async with server(Script()) as client:
        for path in [f"{PATH}/not-an-id", f"{PATH}?limit=0", f"{PATH}?limit=101", f"{PATH}/{uuid4()}/events?after=-1"]:
            response = await client.get(path)
            assert response.status_code == 422 and "run ID" in response.json()["error"]["message"]
        response = await client.post(PATH, json={"objective": " "})
        assert response.status_code == 422 and "objective" in response.json()["error"]["message"]
        assert (await client.get(f"{PATH}/{uuid4()}")).status_code == 404
        assert (await client.post(f"{PATH}/{uuid4()}/cancel", json={})).status_code == 404
        # A cross-site form cannot send JSON without a CORS preflight.
        assert (await client.post(f"{PATH}/{uuid4()}/cancel")).status_code == 415
        assert (await client.get(PATH)).json() == {"runs": []}


async def test_database_refuses_a_second_backend_and_unknown_versions(tmp_path):
    path = tmp_path / "shared.db"
    store = RunStore(path, 10)
    with pytest.raises(RuntimeError, match="in use"):
        RunStore(path, 10)
    store.close()
    RunStore(path, 10).close()
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 9")
    db.close()
    with pytest.raises(RuntimeError, match="different Orchiraa version"):
        RunStore(path, 10)
    broken = tmp_path / "broken.db"
    broken.write_text("not a database" * 100)
    with pytest.raises(RuntimeError, match="cannot be read"):
        RunStore(broken, 10)


async def test_a_failed_run_keeps_the_tasks_it_finished(clean_environment):
    async with server(Script(fault="second_task")) as client:
        run_id = await start(client, max_tasks=2)
        final = (await events(client, run_id))[-1]
    assert final["type"] == "run_failed" and final["error"]["code"] == "unknown_tool"
    partial = final["partial"]
    assert [t["task_id"] for t in partial["plan"]["tasks"]] == [1, 2]
    finding, = partial["findings"]
    assert finding["task_id"] == 1 and finding["summary"] == "The product is 391"
    assert {e["evidence_id"] for e in partial["evidence"]} == set(finding["evidence_ids"])
    assert all(e["task_id"] == 1 for e in partial["evidence"])
