"""OpenTelemetry traces. Off unless ORCHIRAA_OTEL_ENDPOINT is set.

Spans carry the same metadata as the logs: IDs, route templates, agent and tool names, statuses, durations and
measured token counts. They never carry prompts, outputs, tool arguments, excerpts, credentials or raw upstream
errors. Exceptions are not recorded, because their messages can contain upstream text. Errors are an error code.
"""
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import context, trace
from opentelemetry.trace import Link, Span, SpanKind, Status, StatusCode

from app.core.config import Settings
from app.core.errors import AppError

TRACER = trace.get_tracer("orchiraa")
_provider = None


def configure_telemetry(settings: Settings, version: str) -> None:
    """Install the exporting tracer provider once per process. Without an endpoint, spans cost almost nothing."""
    global _provider
    if settings.otel_endpoint is None or _provider is not None:
        return
    # Imported here so an unused exporter adds nothing to startup.
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({
        "service.name": "orchiraa-backend", "service.version": version}))
    endpoint = str(settings.otel_endpoint).rstrip("/") + "/v1/traces"
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=5)))
    trace.set_tracer_provider(provider)
    _provider = provider


def flush_telemetry() -> None:
    if _provider is not None:
        _provider.force_flush(timeout_millis=5000)


def error_code(exc: BaseException) -> str:
    if isinstance(exc, AppError):
        return exc.code
    return "cancelled" if type(exc).__name__ == "CancelledError" else "internal_error"


@contextmanager
def span(name: str, kind: SpanKind = SpanKind.INTERNAL, **attributes) -> Iterator[Span]:
    """A span that marks failures by error code only."""
    clean = {key: value for key, value in attributes.items() if value is not None}
    with TRACER.start_as_current_span(name, kind=kind, attributes=clean, record_exception=False,
                                      set_status_on_exception=False) as current:
        try:
            yield current
        except BaseException as exc:
            current.set_attribute("error.type", error_code(exc))
            current.set_status(Status(StatusCode.ERROR))
            raise


@contextmanager
def detached_span(name: str, **attributes) -> Iterator[Span]:
    """Start a new trace for background work, linked to the request that started it."""
    origin = trace.get_current_span().get_span_context()
    clean = {key: value for key, value in attributes.items() if value is not None}
    # An empty parent context makes this the root of its own trace.
    with TRACER.start_as_current_span(name, context=context.Context(), attributes=clean, record_exception=False,
                                      set_status_on_exception=False,
                                      links=[Link(origin)] if origin.is_valid else None) as current:
        try:
            yield current
        except BaseException as exc:
            current.set_attribute("error.type", error_code(exc))
            current.set_status(Status(StatusCode.ERROR))
            raise


def record_usage(current: Span, usage) -> None:
    if usage is not None:
        current.set_attribute("gen_ai.usage.input_tokens", usage.input_tokens)
        current.set_attribute("gen_ai.usage.output_tokens", usage.output_tokens)
