import httpx
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from pydantic import ValidationError

from app.core import telemetry
from app.core.config import Settings
from test_research import Script
from test_runs import events, server, start

pytestmark = pytest.mark.anyio
MARKER = "private-objective-marker"
EXPORTER = InMemorySpanExporter()


@pytest.fixture(scope="module", autouse=True)
def tracer_provider():
    """The global provider can be set once per process. Tests read spans from memory."""
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
    trace.set_tracer_provider(provider)
    yield


@pytest.fixture(autouse=True)
def spans():
    EXPORTER.clear()
    yield EXPORTER
    EXPORTER.clear()


def content_free(finished):
    """No span name or attribute may contain the objective or retrieved and generated text."""
    for item in finished:
        text = item.name + repr(dict(item.attributes)) + repr([dict(e.attributes) for e in item.events])
        # Random hex IDs can contain "391", so look for the result as tools and agents write it.
        assert MARKER not in text and "= 391" not in text and "is 391" not in text and "17*23" not in text, item.name


async def test_research_request_traces_route_steps_model_calls_and_tools(api, spans):
    async with api(Script(usage=(10, 3))) as client:
        response = await client.post("/api/v1/workflows/research/run",
                                     json={"objective": f"Calculate {MARKER}", "max_tasks": 1})
    assert response.status_code == 200
    finished = spans.get_finished_spans()
    content_free(finished)
    server_span = next(s for s in finished if s.kind == SpanKind.SERVER)
    assert server_span.name == "POST /api/v1/workflows/research/run"
    assert server_span.attributes["http.route"] == "/api/v1/workflows/research/run"
    assert server_span.attributes["http.response.status_code"] == 200
    assert server_span.attributes["orchiraa.request_id"] == response.headers["X-Request-ID"]
    chats = [s for s in finished if s.name == "chat"]
    assert len(chats) == response.json()["model_calls"]
    assert all(s.kind == SpanKind.CLIENT and s.attributes["gen_ai.provider.name"] == "ollama"
               and s.attributes["gen_ai.usage.input_tokens"] == 10 and s.attributes["gen_ai.usage.output_tokens"] == 3
               for s in chats)
    tools = [s for s in finished if s.name.startswith("tool ")]
    assert {s.attributes["gen_ai.tool.name"] for s in tools} == {"calculator", "datetime"}
    steps = {s.name for s in finished if s.name.startswith("research.step ")}
    assert {"research.step planner", "research.step executor", "research.step report"} <= steps
    # Everything belongs to the request's trace.
    assert {s.context.trace_id for s in finished} == {server_span.context.trace_id}


async def test_provider_failure_marks_spans_with_a_code_only(api, spans):
    def fail(request):
        return httpx.Response(500, text=f"upstream {MARKER}")

    async with api(fail) as client:
        response = await client.post("/api/v1/agents/run", json={"objective": MARKER})
    assert response.status_code == 502
    finished = spans.get_finished_spans()
    content_free(finished)
    chat = next(s for s in finished if s.name == "chat")
    assert chat.status.status_code == StatusCode.ERROR and chat.attributes["error.type"] == "provider_failure"
    assert not chat.events  # Exceptions are not recorded: their messages can hold upstream text.
    server_span = next(s for s in finished if s.kind == SpanKind.SERVER)
    assert server_span.status.status_code == StatusCode.ERROR
    assert server_span.attributes["http.response.status_code"] == 502


async def test_background_run_has_its_own_trace_linked_to_the_request(clean_environment, spans):
    async with server(Script(fault="citation", usage=(10, 3))) as client:
        run_id = await start(client, objective=f"Calculate {MARKER}", max_tasks=1)
        await events(client, run_id)
    finished = spans.get_finished_spans()
    content_free(finished)
    run = next(s for s in finished if s.name == "research.run")
    request = next(s for s in finished if s.name == "POST /api/v1/runs")
    assert run.parent is None and run.context.trace_id != request.context.trace_id
    # The link points into the starting request's trace (at FastAPI's endpoint span inside it).
    assert [link.context.trace_id for link in run.links] == [request.context.trace_id]
    assert run.attributes["orchiraa.execution_id"] == run_id
    assert run.status.status_code == StatusCode.ERROR and run.attributes["error.type"] == "invalid_evidence_reference"
    assert run.attributes["gen_ai.usage.input_tokens"] > 0


async def test_rejected_requests_are_traced_without_a_route(api, spans):
    async with api() as client:
        await client.get("/api/v1/runs", headers={"Authorization": "Bearer wrong"})
    server_span = next(s for s in spans.get_finished_spans() if s.kind == SpanKind.SERVER)
    assert server_span.attributes["http.response.status_code"] == 401
    assert server_span.attributes["orchiraa.request_id"]
    content_free(spans.get_finished_spans())


@pytest.mark.parametrize("url", ["http://127.0.0.1:4318", "http://localhost:4318/", "http://jaeger:4318",
                                 "http://host.docker.internal:4318"])
def test_local_collectors_are_accepted(clean_environment, url):
    Settings(_env_file=None, model="m", otel_endpoint=url)


def test_empty_endpoint_means_off(clean_environment, monkeypatch):
    monkeypatch.setenv("ORCHIRAA_OTEL_ENDPOINT", "")
    assert Settings(_env_file=None, model="m").otel_endpoint is None


@pytest.mark.parametrize("url", ["https://collector.example.com:4318", "http://jaeger:4318/v1/traces",
                                 "http://user:pw@127.0.0.1:4318", "http://jaeger.example.com:4318"])
def test_remote_collectors_are_refused(clean_environment, url):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model="m", otel_endpoint=url)


def test_exporter_targets_the_traces_path_only_when_configured(clean_environment, monkeypatch):
    created, installed = [], []
    import opentelemetry.exporter.otlp.proto.http.trace_exporter as otlp

    monkeypatch.setattr(otlp, "OTLPSpanExporter", lambda **kwargs: created.append(kwargs) or InMemorySpanExporter())
    monkeypatch.setattr(trace, "set_tracer_provider", installed.append)
    monkeypatch.setattr(telemetry, "_provider", None)
    telemetry.configure_telemetry(Settings(_env_file=None, model="m"), "9.9.9")
    assert created == [] and installed == []
    telemetry.configure_telemetry(Settings(_env_file=None, model="m", otel_endpoint="http://127.0.0.1:4318"), "9.9.9")
    assert created == [{"endpoint": "http://127.0.0.1:4318/v1/traces", "timeout": 5}]
    assert installed[0].resource.attributes["service.name"] == "orchiraa-backend"
    assert installed[0].resource.attributes["service.version"] == "9.9.9"
    installed[0].shutdown()
