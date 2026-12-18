from dataclasses import dataclass
from typing import Protocol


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
