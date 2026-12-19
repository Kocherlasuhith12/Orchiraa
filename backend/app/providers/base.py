from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol

# A longer limit for model calls made inside one block, such as a run's final report. None: the configured limit.
CALL_TIMEOUT: ContextVar[float | None] = ContextVar("call_timeout", default=None)


@contextmanager
def call_timeout(seconds: float):
    token = CALL_TIMEOUT.set(seconds)
    try:
        yield
    finally:
        CALL_TIMEOUT.reset(token)


def timeout_for(configured: float) -> float:
    return CALL_TIMEOUT.get() or configured


@dataclass(frozen=True)
class Usage:
    """Token counts exactly as the provider reported them for one call."""

    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Generation:
    text: str
    model: str
    # None when the provider did not report both counts. Orchiraa never estimates them.
    usage: Usage | None = None


class ModelProvider(Protocol):
    async def generate(self, objective: str) -> Generation: ...

    async def has_model(self) -> bool: ...


def reported_usage(input_tokens: object, output_tokens: object) -> Usage | None:
    """Accept counts only when both are present non-negative integers."""
    if (isinstance(input_tokens, int) and isinstance(output_tokens, int)
            and not isinstance(input_tokens, bool) and not isinstance(output_tokens, bool)
            and input_tokens >= 0 and output_tokens >= 0):
        return Usage(input_tokens, output_tokens)
    return None
