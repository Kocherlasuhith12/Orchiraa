from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Generation:
    text: str
    model: str


class ModelProvider(Protocol):
    async def generate(self, objective: str) -> Generation: ...

    async def has_model(self) -> bool: ...
