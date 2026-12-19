import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app.api.routes import get_provider
from app.core.config import Settings
from app.main import create_app
from app.providers.openai_compatible import OpenAICompatibleProvider
from conftest import AUTH
from test_api import assert_error
from test_research import Script

pytestmark = pytest.mark.anyio
RUN = "/api/v1/agents/run"


@pytest.fixture
def compatible(clean_environment):
    @asynccontextmanager
    async def open_api(handler, **config):
        settings = Settings(_env_file=None, model="local-model", provider="openai_compatible", **config)
        app = create_app(settings)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://llm.test/v1/") as upstream:
            app.dependency_overrides[get_provider] = lambda: OpenAICompatibleProvider(upstream, settings)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test",
                                         headers=AUTH) as client:
                yield client
    return open_api


def completion(content, model="served-model", usage=None, status=200):
    body = {"model": model, "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                         "finish_reason": "stop"}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(status, json=body)


async def test_plain_generation_payload_output_and_usage(compatible):
    def reply(request):
        assert request.method == "POST" and request.url.path == "/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload == {"model": "local-model", "messages": [{"role": "user", "content": "Summarize"}],
                           "stream": False, "max_tokens": 1024}
        return completion("Answer", usage={"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13})

    async with compatible(reply) as client:
        result = (await client.post(RUN, json={"objective": "Summarize"})).json()
    assert result["output"] == "Answer" and result["model"] == "served-model"
    assert result["token_usage"] == {"input_tokens": 9, "output_tokens": 4, "total_tokens": 13,
                                     "reported_calls": 1, "unreported_calls": 0}


async def test_thinking_off_asks_the_server_for_no_reasoning(compatible):
    def reply(request):
        assert json.loads(request.content)["reasoning_effort"] == "none"
        return completion("Answer")

    async with compatible(reply, thinking_mode="off") as client:
        assert (await client.post(RUN, json={"objective": "x"})).status_code == 200


async def test_research_runs_end_to_end_with_schema_constrained_output(compatible):
    """Translate the scripted Ollama replies, so the same research script drives this adapter."""
    script = Script()

    def reply(request):
        payload = json.loads(request.content)
        assert payload["temperature"] == 0
        response_format = payload["response_format"]
        assert response_format["type"] == "json_schema" and response_format["json_schema"]["strict"] is True
        ollama_style = {"format": response_format["json_schema"]["schema"], "options": {"temperature": 0},
                        "messages": payload["messages"]}
        answer = json.loads(script(SimpleNamespace(content=json.dumps(ollama_style),
                                                   extensions=request.extensions)).content)
        return completion(answer["message"]["content"], usage={"prompt_tokens": 20, "completion_tokens": 5})

    async with compatible(reply) as client:
        response = await client.post("/api/v1/workflows/research/run", json={"objective": "Calculate", "max_tasks": 1})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed" and "391" in result["final_report"]["executive_summary"]
    assert result["token_usage"]["reported_calls"] == result["model_calls"]
    assert result["token_usage"]["input_tokens"] == 20 * result["model_calls"]


@pytest.mark.parametrize(("reply", "status", "code"), [
    (lambda r: httpx.Response(404, text="private model list"), 503, "model_missing"),
    (lambda r: httpx.Response(500, text="private upstream"), 502, "provider_failure"),
    (lambda r: completion(None), 502, "provider_failure"),
    (lambda r: completion("  "), 502, "provider_failure"),
    (lambda r: completion("<think>private</think>answer"), 502, "provider_failure"),
    (lambda r: httpx.Response(200, json={"model": "m", "choices": []}), 502, "provider_failure"),
    (lambda r: httpx.Response(200, text="private upstream"), 502, "provider_failure"),
])
async def test_failures_keep_the_public_contract(compatible, reply, status, code):
    async with compatible(reply) as client:
        result = await client.post(RUN, json={"objective": "private objective"})
    assert_error(result, status, code)
    assert "private" not in result.text


async def test_offline_server_is_unavailable(compatible):
    def offline(request):
        raise httpx.ConnectError("private upstream")

    async with compatible(offline) as client:
        assert_error(await client.post(RUN, json={"objective": "x"}), 503, "provider_unavailable")
        status = (await client.get("/api/v1/system/status")).json()
    assert status == {"provider": "openai_compatible", "model": "local-model",
                      "provider_status": "unavailable", "model_status": "unknown"}


@pytest.mark.parametrize(("ids", "expected"), [(["local-model"], "installed"), (["other"], "missing")])
async def test_status_lists_server_models(compatible, ids, expected):
    def reply(request):
        assert request.method == "GET" and request.url.path == "/v1/models"
        return httpx.Response(200, json={"object": "list", "data": [{"id": i, "object": "model"} for i in ids]})

    async with compatible(reply) as client:
        status = (await client.get("/api/v1/system/status")).json()
    assert status["provider"] == "openai_compatible" and status["model_status"] == expected


@pytest.mark.parametrize("url", ["http://127.0.0.1:1234/v1", "http://localhost:8080", "http://host.docker.internal:1234/v1"])
def test_local_server_urls_are_accepted(clean_environment, url):
    Settings(_env_file=None, model="m", provider="openai_compatible", openai_url=url)


@pytest.mark.parametrize("overrides", [
    {"openai_url": "https://api.openai.com/v1"}, {"openai_url": "http://user:key@127.0.0.1:1234/v1"},
    {"openai_url": "http://127.0.0.1:1234/v1?key=x"}, {"thinking_mode": "on"},
])
def test_remote_servers_and_ignored_settings_are_refused(clean_environment, overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model="m", provider="openai_compatible", **overrides)


async def test_lifespan_builds_the_configured_client_and_sends_the_key(clean_environment, monkeypatch):
    seen = {}
    real = httpx.AsyncClient

    def recording_client(**kwargs):
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", recording_client)
    key = "local-server-key-0123456789"
    app = create_app(Settings(_env_file=None, model="m", provider="openai_compatible",
                              openai_url="http://127.0.0.1:1234/v1", openai_api_key=key))
    async with app.router.lifespan_context(app):
        provider = app.state.provider
        assert isinstance(provider, OpenAICompatibleProvider)
        assert str(provider.client.base_url) == "http://127.0.0.1:1234/v1/"
        assert provider.client.headers["Authorization"] == f"Bearer {key}"
        assert seen["trust_env"] is False
    assert key not in app.state.settings.model_dump_json()
