import asyncio
import json
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.main import create_app
from conftest import AUTH
from app.services import execution

pytestmark = pytest.mark.anyio
RUN = "/api/v1/agents/run"
STATUS = "/api/v1/system/status"


def assert_error(response, status, code):
    assert response.status_code == status
    error = response.json()["error"]
    assert set(error) == {"code", "message", "request_id"}
    assert error["code"] == code
    assert error["message"]
    assert UUID(error["request_id"]) == UUID(response.headers["X-Request-ID"])


async def test_health_without_provider(api):
    async with api() as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.12.0", "registration": False}


async def test_run_uses_provider_result_and_measured_time(api, monkeypatch):
    times = iter([10_000_000_000, 10_037_250_000])
    monkeypatch.setattr(execution, "perf_counter_ns", lambda: next(times))

    def reply(request):
        assert request.method == "POST" and request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == "fixture:4b"
        assert payload["messages"] == [{"role": "user", "content": "Summarize this"}]
        assert payload["stream"] is False
        assert payload["options"] == {"num_predict": 1024}
        assert "think" not in payload
        return httpx.Response(200, json={"model": "served-tag", "done": True, "prompt_eval_count": 12,
                                        "eval_count": 5, "message": {"role": "assistant", "content": "Test finding"}})

    async with api(reply) as client:
        response = await client.post(RUN, json={"objective": "  Summarize this  "})
    assert response.status_code == 200
    assert response.json() == {"execution_id": response.headers["X-Request-ID"],
                               "status": "completed", "output": "Test finding",
                               "model": "served-tag", "duration_ms": 37,
                               "token_usage": {"input_tokens": 12, "output_tokens": 5, "total_tokens": 17,
                                               "reported_calls": 1, "unreported_calls": 0}}


@pytest.mark.parametrize("counts", [{}, {"eval_count": 5}, {"prompt_eval_count": "12", "eval_count": 5},
                                    {"prompt_eval_count": -1, "eval_count": 5}, {"prompt_eval_count": True, "eval_count": 5}])
async def test_missing_or_malformed_counts_are_unreported_not_guessed(api, counts):
    def reply(request):
        return httpx.Response(200, json={"model": "m", "done": True, **counts,
                                        "message": {"role": "assistant", "content": "Answer"}})

    async with api(reply) as client:
        response = await client.post(RUN, json={"objective": "test"})
    assert response.status_code == 200
    assert response.json()["token_usage"] == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                                              "reported_calls": 0, "unreported_calls": 1}
    assert UUID(response.json()["execution_id"]).version == 4


@pytest.mark.parametrize("body", [{}, {"objective": " \n "}, {"objective": 42},
                                  {"objective": "x" * 8001}, {"objective": "x", "model": "other"}])
async def test_invalid_objective_never_calls_model(api, body):
    async with api() as client:
        assert_error(await client.post(RUN, json=body), 422, "invalid_request")


async def test_malformed_json_and_media_type(api):
    async with api() as client:
        result = await client.post(RUN, content=b'{"objective":"private', headers={"Content-Type": "application/json"})
        assert_error(result, 422, "invalid_request")
        assert "private" not in result.text
        assert_error(await client.post(RUN, content="objective=secret"), 415, "unsupported_media_type")


async def test_body_limit_including_chunked(api):
    async def chunks():
        yield b"x" * 40
        yield b"x" * 30

    async with api(max_body_bytes=64) as client:
        for data in (b"x" * 65, chunks()):
            result = await client.post(RUN, content=data, headers={"Content-Type": "application/json"})
            assert_error(result, 413, "body_too_large")


async def test_upload_deadline(api):
    async def slow_body():
        yield b"{"
        await asyncio.sleep(1)
        yield b"}"

    async with api(upload_timeout_seconds=0.02) as client:
        result = await client.post(RUN, content=slow_body(), headers={"Content-Type": "application/json"})
        assert_error(result, 408, "upload_timeout")


@pytest.mark.parametrize(("mode", "status", "code"), [
    ("offline", 503, "provider_unavailable"), ("missing", 503, "model_missing"),
    ("failed", 502, "provider_failure"), ("bad_json", 502, "provider_failure"),
    ("partial", 502, "provider_failure"), ("timeout", 504, "provider_timeout"),
    ("deadline", 504, "provider_timeout"), ("unexpected", 500, "internal_error"),
])
async def test_generation_failure(api, mode, status, code):
    async def fail(request):
        if mode == "offline":
            raise httpx.ConnectError("private upstream")
        if mode == "timeout":
            raise httpx.ReadTimeout("private upstream")
        if mode == "deadline":
            await asyncio.sleep(1)
        if mode == "unexpected":
            raise RuntimeError("private upstream")
        if mode == "partial":
            return httpx.Response(200, json={"done": False, "model": "fixture:4b",
                                  "message": {"role": "assistant", "content": "private upstream"}})
        return httpx.Response({"failed": 500, "missing": 404, "bad_json": 200}[mode], text="private upstream")

    async with api(fail, timeout_seconds=0.02) as client:
        result = await client.post(RUN, json={"objective": "private objective"})
    assert_error(result, status, code)
    assert "private" not in result.text


@pytest.mark.parametrize(("tags", "expected"), [(["fixture:4b"], "installed"), ([], "missing")])
async def test_status_checks_configured_model(api, tags, expected):
    def reply(request):
        assert request.method == "GET" and request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": tag} for tag in tags]})

    async with api(reply) as client:
        result = await client.get(STATUS)
    assert result.json() == {"provider": "ollama", "model": "fixture:4b",
                             "provider_status": "available", "model_status": expected}


async def test_offline_status_is_distinct_from_missing_model(api):
    def offline(request):
        raise httpx.ConnectError("internal endpoint")

    async with api(offline) as client:
        result = await client.get(STATUS)
    assert result.status_code == 200
    assert result.json()["provider_status"] == "unavailable"
    assert result.json()["model_status"] == "unknown"


async def test_cors_origin_allowlist(api):
    async with api(cors_origins=["http://localhost:3000"]) as client:
        for origin in ("http://localhost:3000", "https://other.example"):
            response = await client.get("/health", headers={"Origin": origin})
            expected = origin if origin == "http://localhost:3000" else None
            assert response.headers.get("Access-Control-Allow-Origin") == expected


async def test_denied_preflight_has_safe_json_error(api):
    async with api(cors_origins=["http://localhost:3000"]) as client:
        response = await client.options(RUN, headers={
            "Origin": "https://other.example", "Access-Control-Request-Method": "POST",
        })
        assert_error(response, 400, "cors_denied")
        assert "Access-Control-Allow-Origin" not in response.headers


async def test_invalid_content_length_rejected_before_inference(api):
    async with api() as client:
        result = await client.post(RUN, json={"objective": "test"}, headers={"Content-Length": "invalid"})
    assert_error(result, 400, "invalid_length")


async def test_routing_errors_keep_status_and_allowed_methods(api):
    async with api() as client:
        missing = await client.get("/absent")
        wrong_method = await client.get(RUN)
    assert_error(missing, 404, "http_error")
    assert missing.json()["error"]["message"] == "Not Found"
    assert_error(wrong_method, 405, "http_error")
    assert wrong_method.headers["allow"] == "POST"


async def test_nonstandard_http_exception_preserves_contract(clean_environment):
    app = create_app(Settings(_env_file=None, model="fixture"))

    @app.get("/test-status")
    async def custom_status():
        raise HTTPException(499, detail="private diagnostic")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH) as client:
        result = await client.get("/test-status")
    assert_error(result, 499, "http_error")
    assert result.json()["error"]["message"] == "HTTP request failed."


@pytest.mark.parametrize("state", ["timeout", "error"])
async def test_failed_model_probe_reports_unknown_model(api, state):
    def reply(request):
        if state == "timeout":
            raise httpx.ReadTimeout("test timeout")
        return httpx.Response(200, json={"invalid": "model list"})

    async with api(reply) as client:
        result = await client.get(STATUS)
    assert result.status_code == 200
    assert result.json() == {"provider": "ollama", "model": "fixture:4b",
                             "provider_status": state, "model_status": "unknown"}


@pytest.mark.parametrize(("tag", "expected"), [("fixture:latest", "installed"), ("fixture:4b", "missing")])
async def test_untagged_model_resolves_latest(api, tag, expected):
    def reply(request):
        return httpx.Response(200, json={"models": [{"name": tag}]})

    async with api(reply, model="fixture") as client:
        result = await client.get(STATUS)
    assert result.json()["model_status"] == expected


@pytest.mark.parametrize(("mode", "think"), [("on", True), ("off", False)])
async def test_explicit_generation_options_only_return_final_text(api, mode, think):
    def reply(request):
        payload = json.loads(request.content)
        assert payload["think"] is think
        assert payload["options"] == {"num_predict": 77}
        return httpx.Response(200, json={"model": "fixture", "done": True, "message": {
            "role": "assistant", "thinking": "internal-marker", "content": "Final answer",
        }})

    async with api(reply, thinking_mode=mode, max_generation_tokens=77) as client:
        result = await client.post(RUN, json={"objective": "test"})
    assert result.status_code == 200 and result.json()["output"] == "Final answer"
    assert "internal-marker" not in result.text


@pytest.mark.parametrize("content", ["", " \t\n ", "<think>internal-marker</think>answer"])
async def test_invalid_final_answer_never_falls_back_to_reasoning(api, content, capfd):
    def reply(request):
        return httpx.Response(200, json={"model": "fixture", "done": True, "message": {
            "role": "assistant", "thinking": "internal-marker", "content": content,
        }})

    async with api(reply) as client:
        result = await client.post(RUN, json={"objective": "test"})
    assert_error(result, 502, "provider_failure")
    assert "internal-marker" not in result.text
    assert "internal-marker" not in "".join(capfd.readouterr())
