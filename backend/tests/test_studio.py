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
        # No revision is allowed, so the questioned finding is published with the reviewer's issue as a caveat.
        assert final["type"] == "run_completed"
        caveats = final["result"]["final_report"]["review_limitations"]
        assert caveats[0].startswith("Not fully verified") and caveats[0].endswith(": Explain")
        assert [v["verdict"] for v in final["result"]["verification_results"]] == ["revision_required"]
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


async def test_a_switched_off_tool_is_kept_from_later_runs(clean_environment):
    model = Recorder()
    async with server(model) as client:
        off = await client.put("/api/v1/tools/wikipedia_search", json={"enabled": False})
        assert off.status_code == 200, off.text
        assert off.json()["enabled"] is False and off.json()["available"] is False
        tools = {t["name"]: t for t in (await client.get("/api/v1/tools")).json()["tools"]}
        assert tools["wikipedia_search"]["enabled"] is False and tools["calculator"]["enabled"] is True
        missing = await client.put("/api/v1/tools/shell", json={"enabled": False})
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "tool_not_found"
        assert (await client.put("/api/v1/tools/calculator", json={"enabled": "no"})).status_code == 422
        run_id = await start(client, max_tasks=1)
        assert (await events(client, run_id))[-1]["type"] == "run_completed"
        plan = json.loads(model.prompts[0].splitlines()[-1])
        assert "wikipedia_search" not in plan["tools"] and "calculator" in plan["tools"]
        on = await client.put("/api/v1/tools/wikipedia_search", json={"enabled": True})
        assert on.json()["enabled"] is True
        audit = (await client.get("/api/v1/audit")).json()["events"]
        assert [e["detail"] for e in audit if e["event"] == "tool.switched"] == [{"enabled": True}, {"enabled": False}]

        # Only an administrator switches tools.
        secret = "a long password!"
        for name in ("first@example.com", "second@example.com"):
            guest = guest_of(client)
            await guest.post("/api/v1/register", json={"username": name, "password": secret})
        refused = await guest.put("/api/v1/tools/calculator", json={"enabled": False})
        assert refused.status_code == 403


async def test_a_run_with_no_tool_to_call_is_refused_before_it_starts(clean_environment):
    model = Recorder()
    async with server(model) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE)).json()
        for name in ("calculator", "datetime"):
            assert (await client.put(f"/api/v1/tools/{name}", json={"enabled": False})).status_code == 200
        # The template offers only switched-off tools. Other tools stay on, so a plain run starts.
        refused = await client.post(PATH, json={"objective": "Calculate", "template_id": template["template_id"]})
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "no_tools_available"
        assert "Tool registry" in refused.json()["error"]["message"]
        names = [t["name"] for t in (await client.get("/api/v1/tools")).json()["tools"]]
        for name in names:
            await client.put(f"/api/v1/tools/{name}", json={"enabled": False})
        for path in (PATH, "/api/v1/workflows/research/stream", "/api/v1/workflows/research/run"):
            response = await client.post(path, json={"objective": "Calculate"})
            assert response.status_code == 409 and response.json()["error"]["code"] == "no_tools_available", path
        assert model.prompts == [] and (await client.get(PATH)).json()["runs"] == []
        # The model slot was not taken, so a run starts as soon as a tool is back.
        await client.put("/api/v1/tools/calculator", json={"enabled": True})
        assert (await client.post(PATH, json={"objective": "What is 2 + 3?"})).status_code == 202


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


async def test_quick_arithmetic_follows_the_template(clean_environment):
    model = Recorder()
    async with server(model) as client:
        asking = (await client.post("/api/v1/templates", json=TEMPLATE | {"approval": "always"})).json()
        run_id = await start(client, "add 2 + 3", template_id=asking["template_id"])
        waiting, = await wait_for(lambda: pending(client))
        assert waiting["calls"] == [{"tool_name": "calculator", "arguments": {"expression": "2 + 3"}, "network": False}]
        await client.post(f"/api/v1/approvals/{waiting['approval_id']}", json={"decision": "approve"})
        final = (await events(client, run_id))[-1]
        assert final["type"] == "run_completed" and final["result"]["model_calls"] == 0
        assert final["result"]["final_report"]["executive_summary"] == "2 + 3 = 5"
        assert model.prompts == []
        # Without the calculator the template's run cannot take the shortcut, so the agents plan it.
        clockwork = (await client.post("/api/v1/templates", json=TEMPLATE | {"name": "Clock", "tools": ["datetime"]})
                     ).json()
        run_id = await start(client, "add 2 + 3", template_id=clockwork["template_id"])
        await events(client, run_id)
        assert model.prompts


async def test_network_policy_asks_only_for_network_tools(clean_environment):
    async with server(Script()) as client:
        template = (await client.post("/api/v1/templates", json=TEMPLATE | {"approval": "network"})).json()
        run_id = await start(client, template_id=template["template_id"])
        assert (await events(client, run_id))[-1]["type"] == "run_completed"
        assert (await client.get("/api/v1/approvals")).json()["approvals"] == []


def guest_of(client):
    return httpx.AsyncClient(transport=client._transport, base_url="http://api.test")


async def test_sign_up_with_an_email_then_sign_in_with_it(clean_environment):
    secret = "a long password!"
    async with server(Script(), self_registration=False) as client:
        guest = guest_of(client)
        assert (await guest.get("/health")).json()["registration"] is False
        off = await guest.post("/api/v1/register", json={"username": "first@example.com", "password": secret})
        assert off.status_code == 403 and off.json()["error"]["code"] == "registration_disabled"
    # Sign-up is on unless turned off.
    async with server(Script(), sign_in_attempts=10) as client:
        guest = guest_of(client)
        assert (await guest.get("/health")).json()["registration"] is True
        for name in ["newbie", "a@b", "two@@example.com", "spaced name@example.com", "x" * 65 + "@example.com"]:
            bad = await guest.post("/api/v1/register", json={"username": name, "password": secret})
            assert bad.status_code == 422 and bad.json()["error"]["message"].startswith("Enter a valid email"), name
        weak = await guest.post("/api/v1/register", json={"username": "first@example.com", "password": "short"})
        assert weak.json()["error"]["code"] == "weak_password"

        # The first account becomes an administrator, stored in lower case.
        made = await guest.post("/api/v1/register", json={"username": " First@Example.COM ", "password": secret})
        assert made.status_code == 204 and COOKIE in made.cookies
        assert (await guest.get("/api/v1/me")).json() | {"user_id": None} == {
            "kind": "user", "user_id": None, "username": "first@example.com", "role": "admin"}
        await guest.delete("/api/v1/session")
        assert (await guest.get("/api/v1/me")).status_code == 401
        wrong = await guest.post("/api/v1/session", json={"username": "first@example.com", "password": "not it at all"})
        assert wrong.status_code == 401 and wrong.json()["error"]["message"] == "The email or password is not correct."
        again = await guest.post("/api/v1/session", json={"username": "FIRST@example.com", "password": secret})
        assert again.status_code == 204 and (await guest.get("/api/v1/users")).status_code == 200

        # Later accounts get the registration role, operator by default: they run research but manage nothing.
        later = guest_of(client)
        assert (await later.post("/api/v1/register", json={"username": "second@example.com", "password": secret})
                ).status_code == 204
        assert (await later.get("/api/v1/me")).json()["role"] == "operator"
        assert (await later.post(PATH, json={"objective": "Calculate", "max_tasks": 1})).status_code == 202
        assert (await later.get("/api/v1/users")).status_code == 403
        taken = await later.post("/api/v1/register", json={"username": "Second@Example.com", "password": secret})
        assert taken.status_code == 409 and taken.json()["error"]["code"] == "username_taken"
        audit = client.manager.store.db.execute("SELECT event, outcome, target, detail FROM audit").fetchall()
        assert [json.loads(row[3])["role"] for row in audit if row[0] == "user.registered"] == ["admin", "operator"]
        assert secret not in json.dumps(audit)


async def test_sign_up_role_and_limit_are_configurable(clean_environment):
    secret = "a long password!"
    async with server(Script(), registration_role="viewer", sign_in_attempts=3) as client:
        roles = []
        for name in ["one", "two"]:
            guest = guest_of(client)
            assert (await guest.post("/api/v1/register", json={"username": f"{name}@example.com", "password": secret})
                    ).status_code == 204
            roles.append((await guest.get("/api/v1/me")).json()["role"])
        assert roles == ["admin", "viewer"]
        # Every attempt counts against the client, so one address cannot create accounts in bulk.
        weak = await guest_of(client).post("/api/v1/register", json={"username": "three@example.com", "password": "x"})
        assert weak.json()["error"]["code"] == "weak_password"
        locked = await guest_of(client).post("/api/v1/register", json={"username": "four@example.com", "password": secret})
        assert locked.status_code == 429
