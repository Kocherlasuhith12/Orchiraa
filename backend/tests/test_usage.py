import json
import sqlite3
from uuid import uuid4

import httpx
import pytest

from app.agents.structured import StructuredProvider
from app.providers.base import Generation, Usage
from app.storage.runs import RunStore
from app.services.usage import TokenMeter, metered
from test_research import Script
from test_runs import PATH, events, server, start
from test_supervised import Replies
from test_workflow import backend

pytestmark = pytest.mark.anyio
RESEARCH = "/api/v1/workflows/research/run"


def usage(calls, unreported=0, per_call=(10, 3)):
    tokens_in, tokens_out = calls * per_call[0], calls * per_call[1]
    return {"input_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out,
            "reported_calls": calls, "unreported_calls": unreported}


async def test_research_adds_up_every_reported_call(api):
    async with api(Script(usage=(10, 3))) as client:
        response = await client.post(RESEARCH, json={"objective": "Calculate", "max_tasks": 1})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["token_usage"] == usage(result["model_calls"])
    # Each step carries the running total, ending at the final total.
    trace = result["agent_execution_trace"]
    totals = [step["token_usage"]["total_tokens"] for step in trace]
    assert totals == sorted(totals) and trace[-1]["token_usage"] == result["token_usage"]


def with_counts(handler, tokens=(10, 3)):
    """Add Ollama's token counts to every reply of a scripted backend."""
    def reply(request):
        response = handler(request)
        body = json.loads(response.content) | {"prompt_eval_count": tokens[0], "eval_count": tokens[1]}
        return httpx.Response(response.status_code, json=body)
    return reply


async def test_sequential_and_supervised_routes_report_totals(api):
    seen = []
    async with api(with_counts(backend(2, seen))) as client:
        sequential = (await client.post("/api/v1/workflows/run", json={"objective": "Study", "max_tasks": 2})).json()
    assert sequential["token_usage"] == usage(sequential["model_calls"])
    async with api(with_counts(Replies(1))) as client:
        supervised = (await client.post("/api/v1/workflows/supervised/run",
                                        json={"objective": "Compare methods", "max_tasks": 1})).json()
    assert supervised["token_usage"] == usage(supervised["model_calls"])


async def test_unreported_counts_are_never_estimated(api):
    async with api(Script()) as client:
        result = (await client.post(RESEARCH, json={"objective": "Calculate", "max_tasks": 1})).json()
    assert result["token_usage"] == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                                     "reported_calls": 0, "unreported_calls": result["model_calls"]}


async def test_saved_run_keeps_totals_after_restart(clean_environment):
    async with server(Script(usage=(10, 3))) as client:
        run_id = await start(client, max_tasks=1)
        final = (await events(client, run_id))[-1]
        steps = [e for e in await events(client, run_id) if e["type"] == "step_completed"]
        assert all("token_usage" in step for step in steps)
    async with server(Script()) as client:
        run = (await client.get(f"{PATH}/{run_id}")).json()
        listed = (await client.get(PATH)).json()["runs"][0]
    assert run["token_usage"] == listed["token_usage"] == final["result"]["token_usage"]
    assert run["token_usage"]["reported_calls"] == final["result"]["model_calls"]


async def test_failed_run_reports_tokens_spent_before_failure(clean_environment):
    async with server(Script(fault="unknown", usage=(10, 3))) as client:
        run_id = await start(client, max_tasks=1)
        final = (await events(client, run_id))[-1]
        run = (await client.get(f"{PATH}/{run_id}")).json()
    assert final["type"] == "run_failed" and final["error"]["code"] == "unknown_tool"
    # The plan and tool choice were counted before the tool was rejected. No task was accepted.
    assert "partial" not in final
    assert final["token_usage"]["reported_calls"] > 0
    assert run["status"] == "failed" and run["token_usage"] == final["token_usage"]


def test_version_1_database_is_migrated_and_old_runs_stay_unmeasured(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE runs (position INTEGER PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, objective TEXT NOT NULL,
                           max_tasks INTEGER, status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT);
        CREATE TABLE events (run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE, sequence INTEGER NOT NULL,
                             type TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, sequence)) WITHOUT ROWID;
        PRAGMA user_version = 1;""")
    run_id = uuid4()
    db.execute("INSERT INTO runs (run_id, objective, max_tasks, status, created_at, finished_at) VALUES (?,?,?,?,?,?)",
               (str(run_id), "Old", 1, "completed", "2026-12-01T00:00:00+00:00", "2026-12-01T00:01:00+00:00"))
    db.commit()
    db.close()
    store = RunStore(path, 100)
    try:
        assert store.db.execute("PRAGMA user_version").fetchone()[0] == 6
        old = store.get(run_id)
        assert old.objective == "Old" and old.token_usage is None
    finally:
        store.close()


def test_newer_database_is_refused(tmp_path):
    path = tmp_path / "new.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 7")
    db.close()
    with pytest.raises(RuntimeError, match="different Orchiraa version"):
        RunStore(path, 100)


async def test_meter_keeps_structured_support_and_counts_each_call():
    class Plain:
        async def generate(self, objective):
            return Generation("a", "m", Usage(4, 2))

        async def has_model(self):
            return True

    class Structured(Plain):
        async def generate_structured(self, prompt, schema):
            return Generation(json.dumps({}), "m", None)

    meter = TokenMeter()
    plain, structured = metered(Plain(), meter), metered(Structured(), meter)
    assert not isinstance(plain, StructuredProvider) and isinstance(structured, StructuredProvider)
    await plain.generate("x")
    await structured.generate_structured("x", {})
    assert meter.total().model_dump() == {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6,
                                          "reported_calls": 1, "unreported_calls": 1}
