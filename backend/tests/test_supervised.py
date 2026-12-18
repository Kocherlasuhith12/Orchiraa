import asyncio
import json
import logging
from collections import Counter
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import InvalidState
from app.orchestration.supervised import SupervisedGraph, SupervisedRun
from app.providers.base import Generation
from app.schemas.supervised import SupervisedResponse
from app.schemas.workflow import WorkflowRunRequest
from app.services.supervised import SupervisedService

pytestmark = pytest.mark.anyio
PATH = "/api/v1/workflows/supervised/run"
REQUEST = {"objective": "Compare methods"}


class Replies:
    def __init__(self, tasks=1, revisions=0, fault=None):
        self.tasks = tasks
        self.revisions = revisions
        self.fault = fault
        self.calls = []
        self.reviews = Counter()
        self.revision_prompts = []

    def __call__(self, request):
        payload = json.loads(request.content)
        schema = payload["format"]
        kind = schema["title"]
        self.calls.append(kind)
        props = schema["properties"]
        prompt = payload["messages"][0]["content"]
        if kind == "ExecutionPlan":
            data = {"objective": props["objective"]["const"], "tasks": [
                dict(task_id=i, title=f"Task {i}", instruction="Explain", completion_criteria="State benefit")
                for i in range(1, self.tasks + 1)]}
        elif kind == "SupervisorDecision":
            if self.fault == "offline":
                raise httpx.ConnectError("private upstream")
            choice, target = json.loads(prompt.splitlines()[-1])["allowed_pairs"][-1]
            data = dict(action=choice, task_id=target, decision_summary="Advance task")
            if isinstance(self.fault, dict) and self.fault.get("kind") == kind:
                data.update(self.fault["fields"])
        elif kind == "AnalystOutput":
            target = props["task_id"]["const"]
            if "prior_finding" in prompt:
                self.revision_prompts.append(prompt)
            data = dict(task_id=target, summary="The method is useful.", key_points=["Benefit"], criteria_met=True)
        elif kind == "VerificationOutput":
            target = props["task_id"]["const"]
            self.reviews[target] += 1
            revise = self.reviews[target] <= self.revisions
            data = dict(task_id=target, verdict="revision_required" if revise else "accepted",
                        criteria_results=[dict(assessment="Criterion reviewed", met=not revise)],
                        issues=["Missing example"] if revise else [], revision_instruction="Add an example" if revise else None,
                        limitations=["Internal model review only"])
            if isinstance(self.fault, dict) and self.fault.get("kind") == kind:
                data.update(self.fault["fields"])
        else:
            assert kind == "FinalReport"
            data = dict(title="Report", executive_summary="Summary", sections=[
                dict(heading="Methods", content="Findings", related_task_ids=list(range(1, self.tasks + 1)))],
                key_findings=["Benefit"], conclusion="Consider the use case.", limitations=["Model knowledge"])
            if isinstance(self.fault, dict) and self.fault.get("kind") == kind:
                data.update(self.fault["fields"])
        text = "bad json" if self.fault == "bad review" and kind == "VerificationOutput" else json.dumps(data)
        return httpx.Response(200, json={"done": True, "model": "fixture:4b",
                              "message": {"role": "assistant", "content": text}})


@pytest.mark.parametrize(("count", "revisions"), [(1, 0), (2, 0), (1, 1)])
async def test_dynamic_workflow_and_trace(api, count, revisions):
    replies = Replies(count, revisions)
    async with api(replies) as client:
        r = await client.post(PATH, json=REQUEST | {"max_tasks": count})
    assert r.status_code == 200, r.text
    run = SupervisedResponse.model_validate_json(r.content)
    assert run.execution_id == UUID(r.headers["X-Request-ID"])
    assert run.model_calls == len(replies.calls) == 3 + 4 * count * (1 + revisions)
    assert run.steps_executed == len(run.execution_trace) == run.model_calls + 1
    assert run.revisions_performed == revisions * count
    assert run.final_report.basis == "model_generated_analysis"
    assert run.final_report.review_limitations == ["Internal model review only"]
    events = run.execution_trace
    assert [e.sequence_number for e in events] == list(range(1, len(events) + 1))
    assert [e.model_calls for e in events] == [*range(1, run.model_calls + 1), run.model_calls]
    assert all(e.duration_ms >= 0 and e.timestamp.tzinfo and e.status == "completed" for e in events)
    assert events[-1].event_type == "workflow_completed" and replies.calls[-1] == "FinalReport"
    assert [e.task_id for e in events if e.event_type == "task_accepted"] == list(range(count, 0, -1))
    assert [f.task_id for f in run.findings] == list(range(1, count + 1))
    if revisions:
        assert [r.verdict for r in run.verification_results] == ["revision_required", "accepted"]
        assert "Add an example" in replies.revision_prompts[0] and "The method is useful." in replies.revision_prompts[0]


@pytest.mark.parametrize(("kind", "fields", "code"), [
    ("SupervisorDecision", {"action": "shell"}, "supervisor_decision_invalid"),
    ("SupervisorDecision", {"task_id": 7}, "workflow_transition_invalid"),
    ("SupervisorDecision", {"action": "verify_task"}, "workflow_transition_invalid"),
    ("SupervisorDecision", {"action": "generate_report", "task_id": None}, "workflow_transition_invalid"),
    ("SupervisorDecision", {"max_steps": 500}, "supervisor_decision_invalid"),
    ("VerificationOutput", {"verdict": "unclear"}, "verification_output_invalid"),
    ("VerificationOutput", {"task_id": 3}, "verification_output_invalid"),
    ("VerificationOutput", {"verdict": "revision_required", "issues": ["Example needed"]}, "verification_output_invalid"),
    ("VerificationOutput", {"revision_instruction": "Redo it"}, "verification_output_invalid"),
    ("FinalReport", {"sections": []}, "report_output_invalid"),
    ("FinalReport", {"sections": [{"heading": "H", "content": "C", "related_task_ids": [2]}]}, "report_output_invalid"),
    ("FinalReport", {"executive_summary": "x" * 32001}, "report_output_invalid"),
    ("FinalReport", {"model_calls": 1}, "report_output_invalid"),
])
async def test_invalid_model_data_stops_workflow(api, kind, fields, code):
    replies = Replies(fault={"kind": kind, "fields": fields})
    async with api(replies) as client:
        r = await client.post(PATH, json=REQUEST)
    assert r.status_code == 502 and r.json()["error"]["code"] == code
    assert r.headers["X-Request-ID"] == r.json()["error"]["request_id"]
    assert replies.calls[-1] == kind


@pytest.mark.parametrize(("settings", "attempts"), [
    ({"supervisor_max_model_calls": 6}, 0),
    ({"supervisor_max_steps": 7}, 0),
    ({"supervisor_max_model_calls": 10}, 1),
    ({"supervisor_max_steps": 11}, 1),
])
async def test_preflight_and_worst_case_reservations(api, settings, attempts):
    replies = Replies()
    async with api(replies, **settings) as client:
        r = await client.post(PATH, json=REQUEST)
    assert r.status_code == 422 and r.json()["error"]["code"] == "workflow_budget_exceeded"
    assert len(replies.calls) == attempts


@pytest.mark.parametrize(("fault", "revisions", "code"), [
    ("offline", 0, "provider_unavailable"), ("bad review", 0, "verification_output_invalid"),
    (None, 2, "workflow_revision_exhausted"),
])
async def test_failure_propagation_and_exhaustion(api, fault, revisions, code):
    replies = Replies(revisions=revisions, fault=fault)
    async with api(replies) as client:
        r = await client.post(PATH, json=REQUEST)
    assert r.is_error and r.json()["error"]["code"] == code and "private upstream" not in r.text
    assert "FinalReport" not in replies.calls
    if revisions:
        assert replies.calls.count("AnalystOutput") == replies.calls.count("VerificationOutput") == 2


async def test_server_limits_and_request_validation(api):
    async with api(supervisor_max_tasks=1) as client:
        for body, code in [(REQUEST | {"max_tasks": 2}, "workflow_budget_exceeded"),
                           (REQUEST | {"max_model_calls": 99}, "invalid_request"),
                           ({"objective": " "}, "invalid_request")]:
            r = await client.post(PATH, json=body)
            assert r.status_code == 422 and r.json()["error"]["code"] == code


async def test_deadline_cancels_provider(api):
    cancelled = asyncio.Event()

    async def slow(request):
        try:
            await asyncio.sleep(2)
        finally:
            cancelled.set()

    async with api(slow, supervisor_timeout_seconds=0.1) as client:
        r = await client.post(PATH, json=REQUEST)
    assert cancelled.is_set() and r.json()["error"]["code"] == "workflow_timeout" and r.status_code == 504


async def test_cancel_and_refuse_incomplete_finalize(clean_environment):
    entered = asyncio.Event()

    class Slow:
        async def generate(self, prompt):
            entered.set()
            await asyncio.sleep(5)
            return Generation("{}", "test")

    cfg = Settings(_env_file=None, model="test")
    service = SupervisedService(Slow(), cfg)
    pending = asyncio.create_task(service.run(WorkflowRunRequest(**REQUEST), uuid4()))
    await asyncio.wait_for(entered.wait(), 2)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    state = SupervisedRun(uuid4(), "Study", 1, cfg)
    with pytest.raises(InvalidState):
        await SupervisedGraph(Slow(), state).finalize()


async def test_parallel_requests_have_separate_supervised_state(api):
    async with api(Replies(), model_max_active=2) as client:
        responses = await asyncio.gather(*(client.post(PATH, json={"objective": obj}) for obj in ["A", "B"]))
    a, b = (SupervisedResponse.model_validate_json(r.content) for r in responses)
    assert (a.plan.objective, b.plan.objective) == ("A", "B")
    assert a.execution_id != b.execution_id and a.model_calls == b.model_calls == 7

@pytest.mark.parametrize("fault", [None, "offline"])
async def test_lifecycle_logs_have_only_correlated_metadata(api, caplog, monkeypatch, fault):
    logger = logging.getLogger("orchiraa.supervised")
    monkeypatch.setattr(logger, "propagate", False)
    caplog.set_level(logging.INFO, logger=logger.name)
    logger.addHandler(caplog.handler)
    try:
        async with api(Replies(fault=fault)) as client:
            response = await client.post(PATH, json=REQUEST)
    finally:
        logger.removeHandler(caplog.handler)
    records = [r for r in caplog.records if r.name == logger.name and r.msg != "supervised.step"]
    assert [r.msg for r in records] == [
        "supervised.started", "supervised.failed" if fault else "supervised.finished"]
    for record in records:
        fields = record.fields
        expected = {"execution_id", "status", "steps_executed", "model_calls", "duration_ms"}
        if record.msg == "supervised.failed":
            expected.add("error_code")
            assert fields["error_code"] == "provider_unavailable"
        assert set(fields) == expected
        assert fields["execution_id"] == response.headers["X-Request-ID"]
        assert fields["duration_ms"] >= 0 and record.exc_info is None
    assert records[0].fields["model_calls"] == 0
    assert records[-1].fields["model_calls"] == (2 if fault else 7)


@pytest.mark.parametrize("context_limit", [4500, 2048])
async def test_bounded_report_preserves_task_coverage_and_caveats(context_limit):
    from app.agents.structured import compact
    from app.agents.supervised import ReportAgent
    from app.core.errors import ContextLimit
    from app.schemas.workflow import TaskFinding

    limitations = ["Unverified measurement " + str(i) + "x" * 200 for i in range(4)]
    findings = [TaskFinding(task_id=i, title=f"Task {i}", model="test", duration_ms=1,
                            summary="s" * 1600, criteria_met=True,
                            key_points=[f"Essential {i}"] + ["extra" * 64] * 4)
                for i in range(1, 4)]
    dispatched = []

    class Provider:
        async def generate_structured(self, prompt, schema):
            assert len(prompt + "\nSchema: " + compact(schema)) <= context_limit
            data = json.loads(prompt.splitlines()[-1])
            assert data["review_limitations"] == limitations
            assert [(r["task_id"], r["key_points"][0]) for r in data["accepted_findings"]] == [
                (f.task_id, f.key_points[0]) for f in findings]
            return Generation(json.dumps(dict(title="Report", executive_summary="Summary",
                sections=[dict(heading="Results", content="Summary", related_task_ids=[1, 2, 3])],
                key_findings=["Point"], conclusion="Conclusion", limitations=["Unverified"])), "test")

    agent = ReportAgent(Provider(), context_limit, lambda: dispatched.append(True))
    if context_limit == 2048:
        with pytest.raises(ContextLimit):
            await agent.consolidate("Study", findings, limitations)
        assert not dispatched
    else:
        await agent.consolidate("Study", findings, limitations)
        assert dispatched == [True]
