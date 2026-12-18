from time import perf_counter_ns
from uuid import UUID

from app.providers.base import ModelProvider
from app.schemas.api import RunResponse
from app.services.usage import TokenMeter, metered


class ExecutionService:
    def __init__(self, provider: ModelProvider):
        self.provider = provider

    async def run(self, objective: str, execution_id: UUID) -> RunResponse:
        started = perf_counter_ns()
        meter = TokenMeter()
        result = await metered(self.provider, meter).generate(objective)
        return RunResponse(
            execution_id=execution_id,
            output=result.text,
            model=result.model,
            duration_ms=(perf_counter_ns() - started) // 1_000_000,
            token_usage=meter.total(),
        )
