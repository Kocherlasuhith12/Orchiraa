"""Embedding adapters. They share the provider's HTTP client, so vectors come from the same local server."""
import asyncio
import math
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

from app.core.config import Settings
from app.core.errors import KnowledgeError, ProviderFailure, ProviderTimeout, ProviderUnavailable

Vector = list[FiniteFloat]


class Embedder(Protocol):
    model: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbeddings(BaseModel):
    embeddings: list[Vector]


class EmbeddingRow(BaseModel):
    index: int = Field(ge=0)
    embedding: Vector


class OpenAIEmbeddings(BaseModel):
    data: list[EmbeddingRow]


def unit(vectors: list[list[float]], count: int) -> list[list[float]]:
    """Check shape and scale each vector to length 1, so a dot product is the cosine similarity."""
    if len(vectors) != count or not vectors or len({len(v) for v in vectors}) != 1 or not 1 <= len(vectors[0]) <= 8192:
        raise ProviderFailure()
    scaled = []
    for vector in vectors:
        norm = math.sqrt(sum(x * x for x in vector))
        if not norm > 0:
            raise ProviderFailure()
        scaled.append([x / norm for x in vector])
    return scaled


class HttpEmbedder:
    path = ""

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client = client
        self.settings = settings
        self.model = settings.embed_model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            async with asyncio.timeout(self.settings.timeout_seconds):
                response = await self.client.post(self.path, json=self.payload(texts))
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderTimeout() from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailable() from exc
        except httpx.RequestError as exc:
            raise ProviderFailure() from exc
        if response.status_code == 404:
            raise KnowledgeError("embedding_model_missing")
        if not response.is_success:
            raise ProviderFailure()
        try:
            vectors = self.parse(response.content)
        except ValidationError as exc:
            raise ProviderFailure() from exc
        return unit(vectors, len(texts))


class OllamaEmbedder(HttpEmbedder):
    path = "/api/embed"

    def payload(self, texts):
        # Truncation keeps an over-long chunk from failing the whole upload.
        return {"model": self.model, "input": texts, "truncate": True}

    @staticmethod
    def parse(content):
        return OllamaEmbeddings.model_validate_json(content).embeddings


class OpenAICompatibleEmbedder(HttpEmbedder):
    path = "embeddings"

    def payload(self, texts):
        return {"model": self.model, "input": texts}

    @staticmethod
    def parse(content):
        rows = OpenAIEmbeddings.model_validate_json(content).data
        if sorted(r.index for r in rows) != list(range(len(rows))):
            raise ProviderFailure()
        return [r.embedding for r in sorted(rows, key=lambda r: r.index)]


def build_embedder(client: httpx.AsyncClient, settings: Settings) -> Embedder | None:
    if settings.embed_model is None:
        return None
    if settings.provider == "ollama":
        return OllamaEmbedder(client, settings)
    return OpenAICompatibleEmbedder(client, settings)
