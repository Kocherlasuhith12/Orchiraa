import asyncio
import json
import logging
from unittest.mock import AsyncMock

from langgraph.errors import GraphRecursionError
from app.api.routes import get_workflow_service
from app.main import create_app
from conftest import AUTH
from uuid import UUID, uuid4

import httpx
import pytest

from app.agents.analyst import AnalystAgent
from app.agents.planner import PlannerAgent
from app.core.config import Settings
from app.core.errors import AnalystInvalid, BudgetExceeded, ContextLimit, InvalidState, PlanInvalid
from app.orchestration.graph import WorkflowGraph
from app.orchestration.state import WorkflowState
from app.providers.base import Generation
from app.schemas.workflow import ExecutionPlan, PlanTask, TaskFinding, WorkflowRunRequest
from app.services.workflow import WorkflowService

pytestmark = pytest.mark.anyio
PATH = "/api/v1/workflows/run"


def task(i):
    return dict(task_id=i, title=f"Task {i}", instruction="Analyze the topic",
                completion_criteria="Explain one trade-off")


def answer(i):
    return dict(task_id=i, summary="A test summary", key_points=["One point"], criteria_met=True)


class TextProvider:
    """Provider with just the Phase 1 interface."""
    def __init__(self, text):
        self.text = text
        self.prompts = []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        return Generation(self.text, "served-tag")

    async def has_model(self):
        return True


@pytest.mark.parametrize("case", ["json", "empty", "many", "duplicate", "gap", "length", "extra", "objective"])
async def test_planner_rejects_invalid_plan(case):
    plan = {"objective": "Study", "tasks": [task(1), task(2)]}
    match case:
        case "empty": plan["tasks"] = []
        case "many": plan["tasks"].append(task(3))
        case "duplicate": plan["tasks"][1]["task_id"] = 1
        case "gap": plan["tasks"][1]["task_id"] = 3
        case "length": plan["tasks"][0]["title"] = "x" * 161
        case "extra": plan["model_calls"] = 1
        case "objective": plan["objective"] = "Different"
    provider = TextProvider("bad JSON" if case == "json" else json.dumps(plan))
    with pytest.raises(PlanInvalid):
        await PlannerAgent(provider).run("Study", 2, 12000)


@pytest.mark.parametrize("change", [{"task_id": 2}, {"summary": "  "}, {"summary": "x" * 1601},
                                    {"criteria_met": "true"}, {"key_points": ["a"] * 6}, {"model": "fake"}])
async def test_analyst_rejects_invalid_finding(change):
    provider = TextProvider(json.dumps(answer(1) | change))
    with pytest.raises(AnalystInvalid):
        await AnalystAgent(provider).run("Study", PlanTask(**task(1)), [], 12000)


async def test_analyst_limits_context_and_supplies_metadata():
    previous = [TaskFinding(**(answer(i) | {"summary": str(i) * 1500}), title=f"T{i}",
                            model="prior", duration_ms=9) for i in [1, 2]]
    provider = TextProvider(json.dumps(answer(3)))
    finding = await AnalystAgent(provider).run("Study", PlanTask(**task(3)), previous, 3000)
    assert finding.model == "served-tag" and finding.title == "Task 3" and finding.duration_ms >= 0
    assert len(provider.prompts[0]) <= 3000
    assert previous[1].summary in provider.prompts[0] and previous[0].summary not in provider.prompts[0]
    with pytest.raises(ContextLimit):
        await AnalystAgent(provider).run("x" * 3000, PlanTask(**task(3)), [], 3000)
    assert len(provider.prompts) == 1


def backend(count, seen, fault=None):
    def reply(request):
        body = json.loads(request.content)
        assert body["think"] is False
        schema = body["format"]
        if "tasks" in schema["properties"]:
            seen.append("plan")
            obj = schema["properties"]["objective"]["const"]
            content = {"objective": obj, "tasks": [task(i + 1) for i in range(count)]}
        else:
            i = schema["properties"]["task_id"]["const"]
            seen.append(i)
            if i == 2 and fault == "offline":
                raise httpx.ConnectError("private upstream")
            content = answer(i)
            if fault == "wrong":
                content["task_id"] += 1
            if fault == "unmet":
                content["criteria_met"] = False
        return httpx.Response(200, json={"done": True, "model": "served-tag", "message": {
            "role": "assistant", "content": json.dumps(content), "thinking": "private upstream"}})
    return reply


@pytest.mark.parametrize("count", [1, 3])
async def test_graph_orders_tasks_counts_and_correlates(api, count):
    seen = []
    async with api(backend(count, seen)) as client:
        response = await client.post(PATH, json={"objective": "Study", "max_tasks": count})
    assert response.status_code == 200, response.text
    run = response.json()
    assert UUID(run["execution_id"]) == UUID(response.headers["X-Request-ID"])
    ids = list(range(1, count + 1))
    assert seen == ["plan", *ids]
    assert [f["task_id"] for f in run["findings"]] == [t["task_id"] for t in run["plan"]["tasks"]] == ids
    assert (run["model_calls"], run["steps_executed"]) == (count + 1, count + 2)
    assert all(f["model"] == "served-tag" and f["criteria_met"] for f in run["findings"])


@pytest.mark.parametrize(("payload", "expected"), [
    ({"objective": " "}, "invalid_request"), ({"objective": "x", "max_tasks": "2"}, "invalid_request"),
    ({"objective": "x", "max_tasks": 17}, "invalid_request"), ({"objective": "x", "max_steps": 4}, "invalid_request"),
    ({"objective": "x", "max_tasks": 3}, "workflow_budget_exceeded"),
])
async def test_api_rejects_invalid_work_before_dispatch(api, payload, expected):
    async with api(workflow_max_tasks=2) as client:
        r = await client.post(PATH, json=payload)
    assert r.status_code == 422 and r.json()["error"]["code"] == expected
    assert r.headers["X-Request-ID"] == r.json()["error"]["request_id"]


@pytest.mark.parametrize(("count", "budget", "fault", "code", "calls"), [
    (3, 3, None, "plan_invalid", ["plan"]),
    (2, 3, "offline", "provider_unavailable", ["plan", 1, 2]),
    (2, 3, "wrong", "analyst_output_invalid", ["plan", 1]),
    (2, 3, "unmet", "workflow_incomplete", ["plan", 1]),
])
async def test_workflow_fails_closed(api, count, budget, fault, code, calls):
    seen = []
    async with api(backend(count, seen, fault), workflow_max_model_calls=budget) as client:
        r = await client.post(PATH, json={"objective": "Study"})
    assert r.is_error and r.json()["error"]["code"] == code
    assert seen == calls and "private upstream" not in r.text


async def test_workflow_deadline_and_client_cancellation(api, clean_environment):
    stopped = asyncio.Event()

    async def slow(request):
        try:
            await asyncio.sleep(5)
        finally:
            stopped.set()

    async with api(slow, workflow_timeout_seconds=0.1) as client:
        r = await client.post(PATH, json={"objective": "Study"})
    assert stopped.is_set() and r.status_code == 504 and r.json()["error"]["code"] == "workflow_timeout"

    entered = asyncio.Event()

    class SlowProvider(TextProvider):
        async def generate(self, prompt):
            entered.set()
            await asyncio.sleep(5)

    service = WorkflowService(SlowProvider(""), Settings(_env_file=None, model="test"))
    run = asyncio.create_task(service.run(WorkflowRunRequest(objective="Study"), uuid4()))
    await asyncio.wait_for(entered.wait(), 2)
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run


async def test_concurrent_runs_isolate_state(api):
    async with api(backend(2, []), model_max_active=2) as client:
        a, b = await asyncio.gather(*(client.post(PATH, json={"objective": obj}) for obj in ["A", "B"]))
    assert a.json()["plan"]["objective"] == "A" and b.json()["plan"]["objective"] == "B"
    assert a.json()["execution_id"] != b.json()["execution_id"]
    assert a.json()["model_calls"] == b.json()["model_calls"] == 3


async def test_nodes_refuse_insufficient_budget_and_incomplete_state():
    provider = TextProvider("")
    graph = WorkflowGraph(provider, 12000)
    plan = ExecutionPlan(objective="Study", tasks=[PlanTask(**task(1)), PlanTask(**task(2))])
    state = WorkflowState(execution_id=uuid4(), objective="Study", plan=plan, task_results=[],
                          current_task_index=0, step_count=1, model_calls=1, max_tasks=2,
                          max_steps=4, max_model_calls=2, status="running")
    with pytest.raises(BudgetExceeded):
        await graph.analyze_task_node(state)
    state["max_model_calls"] = 3
    with pytest.raises(InvalidState):
        await graph.finalize_node(state)
    state["task_results"] = [TaskFinding(**answer(2), model="test", duration_ms=0, title="Task 2")]
    state.update(current_task_index=1, step_count=2, model_calls=2)
    with pytest.raises(InvalidState):
        await graph.finalize_node(state)
    assert not provider.prompts


async def test_failure_log_counts_attempt_and_omits_content(api, caplog):
    logger = logging.getLogger("orchiraa")
    logger.addHandler(caplog.handler)
    try:
        async with api(backend(2, [], "offline")) as client:
            response = await client.post(PATH, json={"objective": "confidential objective"})
    finally:
        logger.removeHandler(caplog.handler)
    records = [record for record in caplog.records if record.name == "orchiraa.workflow"]
    assert records[0].msg == "workflow.started" and records[-1].msg == "workflow.failed"
    fields = records[-1].fields
    assert fields["execution_id"] == response.headers["X-Request-ID"]
    assert (fields["model_calls"], fields["step_count"], fields["task_id"]) == (3, 3, 2)
    assert fields["error_code"] == "provider_unavailable"
    for record in records:
        assert set(record.fields) <= {"execution_id", "node_name", "task_id", "step_count",
                                      "model_calls", "status", "error_code", "duration_ms"}


async def test_service_text_provider_end_to_end(clean_environment):
    class Plain(TextProvider):
        async def generate(self, prompt):
            schema = json.loads(prompt.split("\nSchema: ")[1])
            self.prompts.append(schema["title"])
            data = {"objective": "Study", "tasks": [task(1)]} if schema["title"] == "ExecutionPlan" else answer(1)
            return Generation(json.dumps(data), "text-model")

    provider = Plain("")
    run = await WorkflowService(provider, Settings(model="test", _env_file=None)).run(
        WorkflowRunRequest(objective="Study"), uuid4())
    assert provider.prompts == ["ExecutionPlan", "AnalystOutput"]
    assert run.model_calls == 2 and run.findings[0].model == "text-model"


async def test_recursion_guard_maps_to_budget(clean_environment, monkeypatch):
    compiled = AsyncMock()
    compiled.ainvoke.side_effect = GraphRecursionError("limit")
    monkeypatch.setattr(WorkflowGraph, "compile", lambda self: compiled)
    with pytest.raises(BudgetExceeded):
        await WorkflowService(TextProvider(""), Settings(model="test", _env_file=None)).run(
            WorkflowRunRequest(objective="Study"), uuid4())


async def test_workflow_service_override(clean_environment):
    app = create_app(Settings(model="test", _env_file=None))
    service = AsyncMock(spec=WorkflowService)
    service.run.side_effect = BudgetExceeded()
    app.dependency_overrides[get_workflow_service] = lambda: service
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
        r = await client.post(PATH, json={"objective": "Study"})
    assert r.json()["error"]["code"] == "workflow_budget_exceeded"
    assert service.run.await_args.args == (WorkflowRunRequest(objective="Study"), UUID(r.headers["X-Request-ID"]))


async def test_oversized_answer_fails_even_when_valid_json():
    text = json.dumps(answer(1)) + " " * 16001
    with pytest.raises(AnalystInvalid):
        await AnalystAgent(TextProvider(text)).run("Study", PlanTask(**task(1)), [], 12000)
