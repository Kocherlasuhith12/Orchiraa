from uuid import UUID

import httpx
import pytest

from app.main import create_app


@pytest.mark.live
@pytest.mark.anyio
async def test_live_ollama_run():
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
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
