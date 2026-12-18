import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.core.security import COOKIE
from test_research import Script
from test_runs import PATH, events, server, start

pytestmark = pytest.mark.anyio
TEMPLATE = {"name": "Numbers only", "description": "Arithmetic", "objective": "Calculate", "max_tasks": 1,
            "tools": ["calculator", "datetime"], "max_revisions": 1, "approval": "none"}


class Recorder(Script):
    """The scripted model, keeping each prompt it was sent."""

    def __init__(self, **options):
        super().__init__(**options)
        self.prompts = []

    def __call__(self, request):
        self.prompts.append(json.loads(request.content)["messages"][0]["content"])
        return super().__call__(request)


async def wait_for(check, seconds=5):
    async with asyncio.timeout(seconds):
        while not (found := await check()):
            await asyncio.sleep(0.02)
    return found


async def pending(client):
    return (await client.get("/api/v1/approvals", params={"status": "pending"})).json()["approvals"]


async def test_templates_are_saved_checked_and_removed(clean_environment):
    async with server(Script()) as client:
        made = await client.post("/api/v1/templates", json=TEMPLATE)
        assert made.status_code == 201, made.text
        template = made.json()
        assert {k: template[k] for k in TEMPLATE} == TEMPLATE
        assert (await client.post("/api/v1/templates", json=TEMPLATE | {"name": "numbers ONLY"})).json()["error"][
            "code"] == "template_name_taken"
        unknown = await client.post("/api/v1/templates", json=TEMPLATE | {"name": "B", "tools": ["shell"]})
        assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "template_tools_invalid"
        for bad in ({"name": ""}, {"approval": "sometimes"}, {"max_revisions": 3}, {"tools": ["calculator"] * 2},
                    {"extra": 1}):
            refused = await client.post("/api/v1/templates", json=TEMPLATE | bad)
            assert refused.status_code == 422 and "template name" in refused.json()["error"]["message"], bad
        path = f"/api/v1/templates/{template['template_id']}"
        changed = await client.put(path, json=TEMPLATE | {"tools": None, "approval": "network"})
        assert changed.json()["tools"] is None and changed.json()["approval"] == "network"
        assert [t["name"] for t in (await client.get("/api/v1/templates")).json()["templates"]] == ["Numbers only"]
        assert (await client.delete(path)).status_code == 204
        assert (await client.get(path)).json()["error"]["code"] == "template_not_found"
        missing = await client.post(PATH, json={"objective": "Calculate", "template_id": str(uuid4())})
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "template_not_found"


async def test_a_template_limits_tools_and_revisions_and_names_the_run(clean_environment):
    model = Recorder(revision=True)
    async with server(model) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE | {
            "tools": ["calculator", "datetime"], "max_revisions": 0})).json()
        run_id = await start(client, template_id=template["template_id"])
        final = (await events(client, run_id))[-1]
        assert final["type"] == "run_failed" and final["error"]["code"] == "workflow_revision_exhausted"
        run = (await client.get(f"{PATH}/{run_id}")).json()
        assert run["template_name"] == "Numbers only" and run["template_id"] == template["template_id"]
        assert run["max_tasks"] == 1
        plan = json.loads(model.prompts[0].splitlines()[-1])
        assert plan["tools"] == ["calculator", "datetime"]


async def test_agent_guidance_reaches_only_its_agent(clean_environment):
    model = Recorder()
    async with server(model) as client:
        agents = (await client.get("/api/v1/agents")).json()["agents"]
        assert [a["name"] for a in agents] == ["planner", "supervisor", "research", "analyst", "verification", "report"]
        assert agents[2]["steps"] == ["research_select", "executor", "research_summarize"]
        saved = await client.put("/api/v1/agents/report", json={"guidance": "  Lead with the number.  "})
        assert saved.json()["guidance"] == "Lead with the number." and saved.json()["updated_by"] == "api-token"
        assert (await client.put("/api/v1/agents/critic", json={"guidance": "x"})).status_code == 404
        assert (await client.put("/api/v1/agents/report", json={"guidance": "x" * 601})).status_code == 422
        run_id = await start(client, max_tasks=1)
        assert (await events(client, run_id))[-1]["type"] == "run_completed"
        audit = (await client.get("/api/v1/audit")).json()["events"]
    marked = [p for p in model.prompts if "Lead with the number." in p]
    assert len(marked) == 1 and '"evidence_ids"' in marked[0] and "Write concise sections" in marked[0]
    change = next(e for e in audit if e["event"] == "agent.guidance_changed")
    assert change["detail"] == {"characters": 21} and "Lead" not in json.dumps(audit)


async def test_approval_pauses_the_run_until_an_operator_decides(clean_environment):
    async with server(Script()) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE | {"approval": "always"})).json()
        run_id = await start(client, template_id=template["template_id"])
        waiting, = await wait_for(lambda: pending(client))
        assert waiting["run_id"] == run_id and [c["tool_name"] for c in waiting["calls"]] == ["calculator", "datetime"]
        assert waiting["calls"][0] == {"tool_name": "calculator", "arguments": {"expression": "17*23"}, "network": False}
        assert (await client.get(f"{PATH}/{run_id}")).json()["status"] == "running"
        path = f"/api/v1/approvals/{waiting['approval_id']}"
        assert (await client.post(path, json={"decision": "maybe"})).status_code == 422
        decided = await client.post(path, json={"decision": "approve"})
        assert decided.json()["status"] == "approved" and decided.json()["decided_by"] == "api-token"
        again = await client.post(path, json={"decision": "reject"})
        assert again.status_code == 409 and again.json()["error"]["code"] == "approval_not_pending"
        seen = await events(client, run_id)
        kinds = [e["type"] for e in seen]
        assert kinds[-1] == "run_completed"
        assert kinds.index("approval_requested") < kinds.index("approval_decided") < kinds.index("evidence")


async def test_rejection_cancellation_and_timeout_end_the_wait(clean_environment):
    async with server(Script(), approval_timeout_seconds=0.2) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE | {"approval": "always"})).json()
        body = {"template_id": template["template_id"]}
        run_id = await start(client, **body)
        assert (await events(client, run_id))[-1]["error"]["code"] == "approval_expired"
    async with server(Script()) as client:
        rejected = await start(client, **body)
        waiting, = await wait_for(lambda: pending(client))
        await client.post(f"/api/v1/approvals/{waiting['approval_id']}", json={"decision": "reject"})
        assert (await events(client, rejected))[-1]["error"]["code"] == "approval_rejected"
        cancelled = await start(client, **body)
        waiting, = await wait_for(lambda: pending(client))
        await client.post(f"{PATH}/{cancelled}/cancel", json={})
        assert (await client.get(f"{PATH}/{cancelled}")).json()["status"] == "cancelled"
        statuses = [a["status"] for a in (await client.get("/api/v1/approvals")).json()["approvals"]]
        assert statuses == ["expired", "rejected", "expired"]


async def test_network_policy_asks_only_for_network_tools(clean_environment):
    async with server(Script()) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE | {"approval": "network"})).json()
        run_id = await start(client, template_id=template["template_id"])
        assert (await events(client, run_id))[-1]["type"] == "run_completed"
        assert (await client.get("/api/v1/approvals")).json()["approvals"] == []


async def test_self_registration_creates_signed_in_viewers(clean_environment):
    async with server(Script()) as client:
        guest = httpx.AsyncClient(transport=client._transport, base_url="http://api.test")
        assert (await guest.get("/health")).json()["registration"] is False
        off = await guest.post("/api/v1/register", json={"username": "newbie", "password": "a long password!"})
        assert off.status_code == 403 and off.json()["error"]["code"] == "registration_disabled"
    async with server(Script(), self_registration=True, sign_in_attempts=3) as client:
        guest = httpx.AsyncClient(transport=client._transport, base_url="http://api.test")
        assert (await guest.get("/health")).json()["registration"] is True
        weak = await guest.post("/api/v1/register", json={"username": "newbie", "password": "short"})
        assert weak.json()["error"]["code"] == "weak_password"
        made = await guest.post("/api/v1/register", json={"username": "newbie", "password": "a long password!"})
        assert made.status_code == 204 and COOKIE in made.cookies
        me = (await guest.get("/api/v1/me")).json()
        assert me["role"] == "viewer" and me["username"] == "newbie"
        assert (await guest.post(PATH, json={"objective": "x"})).status_code == 403
        third = await guest.post("/api/v1/register", json={"username": "NEWBIE", "password": "a long password!"})
        assert third.json()["error"]["code"] == "username_taken"
        locked = await guest.post("/api/v1/register", json={"username": "fourth", "password": "a long password!"})
        assert locked.status_code == 429
        # The lockout covers this client's token too, so read the log directly.
        audit = client.manager.store.db.execute("SELECT event, outcome, target, detail FROM audit").fetchall()
        assert ("user.registered", "success") in [row[:2] for row in audit]
        assert "a long password" not in json.dumps(audit)
