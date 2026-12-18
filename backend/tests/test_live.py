import asyncio
from uuid import UUID

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app
from conftest import AUTH
from app.schemas.workflow import WorkflowRunResponse
from app.schemas.supervised import SupervisedResponse


@pytest.mark.live
@pytest.mark.anyio
async def test_live_ollama_run():
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH,
        ) as client:
            status = (await client.get("/api/v1/system/status")).json()
            assert status["model_status"] == "installed", status
            response = await client.post("/api/v1/agents/run", json={
                "objective": "Name one benefit of testing software. Answer in one short sentence.",
            })
            assert response.status_code == 200, response.text
            run = response.json()
            assert run["status"] == "completed"
            assert UUID(run["execution_id"]).version == 4
            assert run["output"].strip() and run["model"].strip()
            assert run["duration_ms"] >= 0


@pytest.mark.live
@pytest.mark.anyio
async def test_live_workflow_one_task():
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test", headers=AUTH) as client:
            response = await client.post("/api/v1/workflows/run", json={
                "objective": "Explain the purpose of AI agents in one task.", "max_tasks": 1,
            })
    assert response.status_code == 200, response.text
    run = WorkflowRunResponse.model_validate_json(response.content)
    assert str(run.execution_id) == response.headers["X-Request-ID"]
    assert [task.task_id for task in run.plan.tasks] == [finding.task_id for finding in run.findings] == [1]
    assert run.findings[0].criteria_met and run.model_calls == 2 and run.steps_executed == 3


@pytest.mark.live
@pytest.mark.anyio
async def test_live_supervised_workflow():
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
            response = await client.post("/api/v1/workflows/supervised/run", json={
                "objective": "Explain why structured outputs are useful in AI systems.", "max_tasks": 1,
            })
    assert response.status_code == 200, response.text
    run = SupervisedResponse.model_validate_json(response.content)
    assert run.execution_id == UUID(response.headers["X-Request-ID"])
    assert [t.task_id for t in run.plan.tasks] == [f.task_id for f in run.findings] == [1]
    assert run.verification_results[-1].verdict == "accepted"
    assert run.model_calls == 7 + 4 * run.revisions_performed
    assert run.steps_executed == len(run.execution_trace) == run.model_calls + 1

@pytest.mark.live
@pytest.mark.anyio
async def test_live_research_calculation():
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
            response = await client.post("/api/v1/workflows/research/run", json={
                "objective": "Use the calculator to multiply 17 by 23. Report the product.", "max_tasks": 1})
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["final_report"]["sources"][0]["source_type"] == "calculator"
    assert "391" in run["final_report"]["sources"][0]["excerpt"]
    assert run["verification_results"][-1]["verdict"] == "accepted"
    # Ollama reports token counts on every reply.
    assert run["token_usage"]["reported_calls"] == run["model_calls"] and run["token_usage"]["output_tokens"] > 0
    print({k: run[k] for k in ("model_calls", "tool_calls", "steps_executed", "duration_ms", "token_usage")})


@pytest.mark.live
@pytest.mark.anyio
async def test_live_template_run_waits_for_approval():
    from test_stream import parse
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=AUTH, timeout=None) as client:
            template = await client.post("/api/v1/templates", json={
                "name": "Live approval", "description": "Arithmetic", "objective": "Calculate", "max_tasks": 1,
                "tools": ["calculator"], "max_revisions": 1, "approval": "always"})
            assert template.status_code == 201, template.text
            started = await client.post("/api/v1/runs", json={
                "objective": "Use the calculator to multiply 17 by 23. Report the product.",
                "template_id": template.json()["template_id"]})
            assert started.status_code == 202, started.text
            run_id = started.json()["run_id"]
            async with asyncio.timeout(600):
                while not (waiting := (await client.get(
                        "/api/v1/approvals", params={"status": "pending"})).json()["approvals"]):
                    assert (await client.get(f"/api/v1/runs/{run_id}")).json()["status"] == "running"
                    await asyncio.sleep(1)
            request, = waiting
            assert request["run_id"] == run_id and {c["tool_name"] for c in request["calls"]} == {"calculator"}
            decided = await client.post(f"/api/v1/approvals/{request['approval_id']}", json={"decision": "approve"})
            assert decided.json()["status"] == "approved", decided.text
            async with asyncio.timeout(600):
                seen = parse((await client.get(f"/api/v1/runs/{run_id}/events")).text)
    kinds = [e["type"] for e in seen]
    assert kinds[-1] == "run_completed", seen[-1]
    assert kinds.index("approval_requested") < kinds.index("approval_decided") < kinds.index("evidence")
    report = seen[-1]["result"]["final_report"]
    assert any(s["source_type"] == "calculator" and "391" in s["excerpt"] for s in report["sources"])
    print({"events": len(kinds), "model_calls": seen[-1]["result"]["model_calls"],
           "duration_ms": seen[-1]["result"]["duration_ms"], "calls": request["calls"]})


@pytest.mark.live
@pytest.mark.anyio
async def test_live_openai_compatible_adapter_via_ollama_v1():
    """Ollama also serves the OpenAI chat completions API under /v1, so it can stand in for LM Studio or vLLM."""
    base = Settings()
    # qwen3 thinks by default, and thinking can use the whole budget before the answer starts.
    settings = Settings(provider="openai_compatible", thinking_mode="off",
                        openai_url=str(base.ollama_url).rstrip("/") + "/v1")
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
            status = (await client.get("/api/v1/system/status")).json()
            assert status["provider"] == "openai_compatible" and status["model_status"] == "installed", status
            response = await client.post("/api/v1/workflows/research/run", json={
                "objective": "Use the calculator to multiply 17 by 23. Report the product.", "max_tasks": 1})
    assert response.status_code == 200, response.text
    run = response.json()
    assert "391" in run["final_report"]["sources"][0]["excerpt"]
    assert run["token_usage"]["reported_calls"] == run["model_calls"]
    print({k: run[k] for k in ("model_calls", "tool_calls", "steps_executed", "duration_ms", "token_usage")})

@pytest.mark.live
@pytest.mark.anyio
async def test_live_research_wikipedia(request):
    if not request.config.getoption("--live-wikipedia"):
        pytest.skip("Enable external retrieval with --live-wikipedia")
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
            response = await client.post("/api/v1/workflows/research/run", json={
                "objective": "Search Wikipedia for FastAPI with query FastAPI. Summarize one detail present in the retrieved excerpt.",
                "max_tasks": 1})
    assert response.status_code == 200, response.text
    run = response.json()
    sources = run["final_report"]["sources"]
    assert any(s["source_type"] == "wikipedia_search" and s["source_url"] and s["excerpt"] for s in sources)
    assert run["verification_results"][-1]["verdict"] == "accepted"
    print({k: run[k] for k in ("model_calls", "tool_calls", "steps_executed", "duration_ms")})
