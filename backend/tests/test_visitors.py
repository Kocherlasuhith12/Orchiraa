"""Accounts that are not administrators see only their own runs and documents, within an hourly allowance."""
import asyncio
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
import pytest

from app.api.routes import get_provider
from app.core.config import Settings
from app.core.limits import VisitorQuota
from app.main import create_app
from app.providers.ollama import OllamaProvider
from conftest import AUTH
from test_accounts import PASSWORD, make_user
from test_knowledge import DOCS, Bag, Pick, upload
from test_research import Script
from test_stream import parse

pytestmark = pytest.mark.anyio
RUNS = "/api/v1/runs"


@asynccontextmanager
async def server(handler=None, **config):
    """The application with accounts, documents and a scripted model. Yields a factory of clients."""
    settings = Settings(_env_file=None, model="test", embed_model="fake-embed", **config)
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler or Script()), base_url="http://ollama.test") as up:
        app.dependency_overrides[get_provider] = lambda: OllamaProvider(up, settings)
        async with app.router.lifespan_context(app):
            app.state.knowledge.embedder = Bag()
            clients = []

            def client(**options):
                made = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test", **options)
                made.app = app
                clients.append(made)
                return made

            try:
                yield client
            finally:
                for made in clients:
                    await made.aclose()


async def visitors(client):
    """The admin token and two signed-in operators, as public sign-up makes them."""
    admin = client(headers=AUTH)
    people = []
    for name in ("ann@example.com", "bob@example.com"):
        await make_user(admin, name, "operator")
        person = client()
        assert (await person.post("/api/v1/session", json={"username": name, "password": PASSWORD})).status_code == 204
        people.append(person)
    return admin, *people


async def finished(client, objective="Calculate"):
    response = await client.post(RUNS, json={"objective": objective, "max_tasks": 1})
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    seen = parse((await client.get(f"{RUNS}/{run_id}/events")).text)
    live = client.app.state.runs.live.get(UUID(run_id))
    if live:
        await asyncio.wait({live.task})
    return run_id, seen[-1]


async def test_each_visitor_sees_only_their_own_runs(clean_environment):
    async with server() as client:
        admin, ann, bob = await visitors(client)
        mine, last = await finished(ann)
        assert last["type"] == "run_completed"
        assert [r["run_id"] for r in (await ann.get(RUNS)).json()["runs"]] == [mine]
        assert (await bob.get(RUNS)).json()["runs"] == []
        # Another visitor's run answers as missing on every route, so its existence is not revealed.
        for method, path in (("GET", f"{RUNS}/{mine}"), ("GET", f"{RUNS}/{mine}/events"),
                             ("POST", f"{RUNS}/{mine}/cancel")):
            refused = await bob.request(method, path, json={} if method == "POST" else None)
            assert refused.status_code == 404 and refused.json()["error"]["code"] == "run_not_found", path
        # Administrators see every run.
        assert (await admin.get(f"{RUNS}/{mine}")).status_code == 200
        theirs, _ = await finished(bob)
        assert {r["run_id"] for r in (await admin.get(RUNS)).json()["runs"]} == {mine, theirs}


async def test_documents_and_memories_stay_with_their_owner(clean_environment):
    async with server(Pick("document_search", "product of 17 and 23")) as client:
        admin, ann, bob = await visitors(client)
        made = await upload(ann)
        assert made.status_code == 201, made.text
        document = made.json()["document_id"]
        assert [d["document_id"] for d in (await ann.get(DOCS)).json()["documents"]] == [document]
        assert (await bob.get(DOCS)).json()["documents"] == []
        assert (await bob.delete(f"{DOCS}/{document}")).json()["error"]["code"] == "document_not_found"

        def offered(tools):
            return {t["name"]: t["available"] for t in tools.json()["tools"]}

        # Document search is offered only to someone with documents of their own.
        assert offered(await ann.get("/api/v1/tools"))["document_search"]
        assert not offered(await bob.get("/api/v1/tools"))["document_search"]
        assert offered(await admin.get("/api/v1/tools"))["document_search"]
        _, last = await finished(ann)
        assert {s["source_type"] for s in last["result"]["final_report"]["sources"]} == {"document_search"}
        # Ann's run is remembered for Ann only.
        assert [m["title"] for m in (await ann.get(DOCS, params={"kind": "run"})).json()["documents"]] == ["Calculate"]
        assert (await bob.get(DOCS, params={"kind": "run"})).json()["documents"] == []
        assert not offered(await bob.get("/api/v1/tools"))["run_memory_search"]
        assert len((await admin.get(DOCS)).json()["documents"]) == 2
        assert (await admin.delete(f"{DOCS}/{document}")).status_code == 204


async def test_only_administrators_change_templates(clean_environment):
    async with server() as client:
        admin, ann, _ = await visitors(client)
        body = {"name": "Numbers", "description": "", "objective": "", "max_tasks": 1, "tools": None,
                "max_revisions": 1, "approval": "none"}
        assert (await ann.post("/api/v1/templates", json=body)).status_code == 403
        made = await admin.post("/api/v1/templates", json=body)
        assert made.status_code == 201
        path = f"/api/v1/templates/{made.json()['template_id']}"
        assert (await ann.put(path, json=body)).status_code == 403
        assert (await ann.delete(path)).status_code == 403
        # Visitors still use them.
        assert (await ann.get("/api/v1/templates")).json()["templates"][0]["name"] == "Numbers"


async def test_approvals_belong_to_the_run_owner(clean_environment):
    async with server() as client:
        admin, ann, bob = await visitors(client)
        template = (await admin.post("/api/v1/templates", json={
            "name": "Ask first", "description": "", "objective": "", "max_tasks": 1, "tools": None,
            "max_revisions": 1, "approval": "always"})).json()
        run_id = (await ann.post(RUNS, json={"objective": "Calculate", "template_id": template["template_id"]})).json()["run_id"]

        async def waiting(person):
            for _ in range(250):
                found = (await person.get("/api/v1/approvals", params={"status": "pending"})).json()["approvals"]
                if found:
                    return found
                await asyncio.sleep(0.02)
            return []

        approval, = await waiting(ann)
        assert approval["run_id"] == run_id
        assert await waiting(admin)
        assert (await bob.get("/api/v1/approvals")).json()["approvals"] == []
        refused = await bob.post(f"/api/v1/approvals/{approval['approval_id']}", json={"decision": "approve"})
        assert refused.status_code == 404 and refused.json()["error"]["code"] == "approval_not_found"
        decided = await ann.post(f"/api/v1/approvals/{approval['approval_id']}", json={"decision": "approve"})
        assert decided.status_code == 200 and decided.json()["status"] == "approved"
        assert parse((await ann.get(f"{RUNS}/{run_id}/events")).text)[-1]["type"] == "run_completed"


async def test_visitors_get_an_hourly_allowance(clean_environment):
    async with server(visitor_runs_per_hour=2) as client:
        admin, ann, bob = await visitors(client)
        await finished(ann)
        made = await upload(ann)
        assert made.status_code == 201
        refused = await ann.post(RUNS, json={"objective": "Calculate"})
        assert refused.status_code == 429 and refused.json()["error"]["code"] == "run_quota_reached"
        assert refused.json()["error"]["message"] == "You have used this hour's questions. Try again in 60 minutes."
        assert 3500 < int(refused.headers["Retry-After"]) <= 3600
        # Every route that starts model work counts, and the allowance is per account.
        for path, body in (("/api/v1/agents/run", {"objective": "Hi"}),
                           ("/api/v1/workflows/research/stream", {"objective": "Calculate"})):
            assert (await ann.post(path, json=body)).json()["error"]["code"] == "run_quota_reached", path
        assert (await upload(ann)).json()["error"]["code"] == "run_quota_reached"
        _, last = await finished(bob)
        assert last["type"] == "run_completed"
        # Administrators have no allowance.
        for _ in range(3):
            await finished(admin)


async def test_a_busy_model_costs_no_allowance(clean_environment):
    gate = asyncio.Event()

    class Slow(Script):
        async def handle(self, request):
            await gate.wait()
            return self(request)

    slow = Slow()
    async with server(lambda request: slow.handle(request), visitor_runs_per_hour=1) as client:
        admin, ann, _ = await visitors(client)
        running = (await admin.post(RUNS, json={"objective": "Calculate", "max_tasks": 1})).json()["run_id"]
        busy = await ann.post(RUNS, json={"objective": "Calculate"})
        assert busy.status_code == 409 and busy.json()["error"] == {
            "code": "run_limit_reached", "message": "The model is answering another question. Try again in a few minutes.",
            "request_id": busy.headers["X-Request-ID"]}
        assert (await ann.post("/api/v1/agents/run", json={"objective": "Hi"})).json()["error"]["code"] == "run_limit_reached"
        gate.set()
        await asyncio.wait({admin.app.state.runs.live[UUID(running)].task})
        _, last = await finished(ann)
        assert last["type"] == "run_completed"


def test_runs_from_before_owners_are_visible_to_administrators_only(tmp_path):
    from uuid import uuid4

    from app.storage.runs import RunStore
    store = RunStore(tmp_path / "old.db", 10)
    old, ann = uuid4(), uuid4()
    store.create(old, "Before 0.18.0", None)
    store.create(ann, "Ann's", None, owner="ann")
    assert [r.objective for r in store.recent(5)] == ["Ann's", "Before 0.18.0"]
    assert [r.objective for r in store.recent(5, "ann")] == ["Ann's"]
    assert store.get(old, "ann") is None and store.get(old) is not None
    store.close()


def test_the_allowance_rolls_over_after_an_hour():
    now = [0.0]
    quota = VisitorQuota(2, clock=lambda: now[0])
    assert quota.wait("a") == 0
    quota.spend("a")
    now[0] = 600
    quota.spend("a")
    assert quota.wait("a") == 3000 and quota.wait("b") == 0
    # The first start leaves the window after an hour, which frees one place.
    now[0] = 3600
    assert quota.wait("a") == 0
    quota.spend("a")
    assert quota.wait("a") == 600
    now[0] = 4200
    assert quota.wait("a") == 0
    # Zero means no allowance at all.
    off = VisitorQuota(0)
    for _ in range(5):
        off.spend("a")
    assert off.wait("a") == 0 and off.started == {}
