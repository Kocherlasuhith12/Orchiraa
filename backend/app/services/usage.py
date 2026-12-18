from app.agents.structured import StructuredProvider
from app.core.telemetry import SpanKind, record_usage, span
from app.providers.base import Generation, ModelProvider
from app.schemas.api import TokenUsage


class TokenMeter:
    """Adds up the token counts providers report for one execution. Nothing is estimated."""

    def __init__(self):
        self.input_tokens = 0
        self.output_tokens = 0
        self.reported_calls = 0
        self.unreported_calls = 0

    def record(self, generation: Generation) -> None:
        if generation.usage is None:
            self.unreported_calls += 1
            return
        self.reported_calls += 1
        self.input_tokens += generation.usage.input_tokens
        self.output_tokens += generation.usage.output_tokens

    def total(self) -> TokenUsage:
        return TokenUsage(input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                          total_tokens=self.input_tokens + self.output_tokens,
                          reported_calls=self.reported_calls, unreported_calls=self.unreported_calls)


class MeteredProvider:
    """Counts tokens and traces each model call. Spans hold names and counts, never prompts or outputs."""

    def __init__(self, provider: ModelProvider, meter: TokenMeter):
        self.provider = provider
        self.meter = meter
        name = getattr(provider, "name", None)
        self.system = name if isinstance(name, str) else type(provider).__name__

    async def _call(self, structured: bool, call) -> Generation:
        with span("chat", SpanKind.CLIENT, **{"gen_ai.operation.name": "chat", "gen_ai.provider.name": self.system,
                                             "orchiraa.structured_output": structured}) as current:
            generation = await call()
            current.set_attribute("gen_ai.response.model", generation.model)
            record_usage(current, generation.usage)
        self.meter.record(generation)
        return generation

    async def generate(self, objective: str) -> Generation:
        return await self._call(False, lambda: self.provider.generate(objective))

    async def has_model(self) -> bool:
        return await self.provider.has_model()


class MeteredStructuredProvider(MeteredProvider):
    async def generate_structured(self, prompt: str, schema: dict) -> Generation:
        return await self._call(True, lambda: self.provider.generate_structured(prompt, schema))


def metered(provider: ModelProvider, meter: TokenMeter) -> MeteredProvider:
    """Wrap a provider for one execution, keeping its structured output support visible."""
    if isinstance(provider, StructuredProvider):
        return MeteredStructuredProvider(provider, meter)
    return MeteredProvider(provider, meter)
