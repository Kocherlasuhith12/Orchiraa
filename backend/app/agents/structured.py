import json
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from app.core.errors import ContextLimit
from app.providers.base import Generation, ModelProvider


@runtime_checkable
class StructuredProvider(Protocol):
    async def generate_structured(self, prompt: str, schema: dict) -> Generation: ...


def compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


async def generate(provider: ModelProvider, prompt: str, schema: dict, limit: int,
                   on_dispatch: Callable[[], None] | None) -> Generation:
    # Count the schema even when it travels outside the text prompt.
    schema_text = compact(schema)
    fallback = prompt + "\nSchema: " + schema_text
    if len(fallback) > limit:
        raise ContextLimit()
    if on_dispatch is not None:
        on_dispatch()
    if isinstance(provider, StructuredProvider):
        return await provider.generate_structured(prompt, schema)
    return await provider.generate(fallback)
