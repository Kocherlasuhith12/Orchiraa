import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.core.config import Settings
from app.providers.ollama import OllamaProvider
from app.schemas.workflow import WorkflowRunRequest
from app.services.research import stream_research
from app.tools.network import registry
from test_research import Script

pytestmark = pytest.mark.anyio
PATH = "/api/v1/workflows/research/stream"


def parse(text):
    blocks = [b for b in text.split("\n\n") if b and not b.startswith(":")]
    events = []
    for block in blocks:
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        data = json.loads(fields["data"])
        assert fields["event"] == data["type"] and int(fields["id"]) == data["sequence"]
        events.append(data)
    return events


async def test_stream_reports_progress_then_result(api):
    async with api(Script(revision=True)) as client:
        r = await client.post(PATH, json={"objective": "Calculate"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = parse(r.text)
    assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
    assert {e["execution_id"] for e in events} == {r.headers["X-Request-ID"]}
    kinds = [e["type"] for e in events]
    assert kinds[0] == "run_started" and kinds[-1] == "run_completed"
    assert kinds.index("plan") < kinds.index("evidence") < kinds.index("review")
    assert [e["review"]["verdict"] for e in events if e["type"] == "review"] == ["revision_required", "accepted"]
    result = events[-1]["result"]
    completed = [e["agent_name"] for e in events if e["type"] == "step_completed"]
    assert completed == [e["agent_name"] for e in events if e["type"] == "step_started"]
    assert completed == [step["agent_name"] for step in result["agent_execution_trace"]]
    assert [e for event in events for e in event.get("evidence", [])] == result["evidence"]


async def test_stream_failure_is_sanitized(api):
    def broken(request):
        raise httpx.ConnectError("private upstream error")

    async with api(broken) as client:
        r = await client.post(PATH, json={"objective": "private question"})
        events = parse(r.text)
        assert [e["type"] for e in events] == ["run_started", "step_started", "run_failed"]
        assert events[-1]["error"]["code"] == "provider_unavailable"
        assert events[-1]["error"]["request_id"] == r.headers["X-Request-ID"]
        assert "private" not in r.text
        for body in [{"objective": " "}, {"objective": "Test", "model": "x"}]:
            rejected = await client.post(PATH, json=body)
            assert rejected.status_code == 422 and rejected.json()["error"]["code"] == "invalid_request"


async def test_stream_hides_unexpected_errors(api, monkeypatch):
    import app.services.research as research

    async def crash(self):
        raise RuntimeError("private internal detail")

    monkeypatch.setattr(research.ResearchWorkflow, "planning", crash)
    async with api() as client:
        r = await client.post(PATH, json={"objective": "Test"})
    assert parse(r.text)[-1]["error"]["code"] == "internal_error" and "private" not in r.text


async def test_closing_stream_cancels_model_call():
    entered, cancelled = asyncio.Event(), asyncio.Event()

    async def slow(request):
        entered.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    cfg = Settings(model="test", _env_file=None)
    async with httpx.AsyncClient(transport=httpx.MockTransport(slow), base_url="http://ollama.test") as upstream:
        stream = stream_research(OllamaProvider(upstream, cfg), cfg, registry(cfg), uuid4(),
                                 WorkflowRunRequest(objective="Test"), heartbeat=0.05)
        assert "run_started" in await anext(stream) and "step_started" in await anext(stream)
        await asyncio.wait_for(entered.wait(), 2)
        assert await anext(stream) == ": keep-alive\n\n"
        await stream.aclose()
    assert cancelled.is_set()
