"""Adapter for local servers that implement the OpenAI chat completions API.

LM Studio, llama.cpp's server, vLLM, LocalAI and Ollama's /v1 endpoint all speak this format. Only loopback
destinations are allowed (see Settings.openai_url), so prompts stay on this machine.
"""
import asyncio
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app.core.config import Settings
from app.core.errors import ModelMissing, ProviderFailure, ProviderTimeout, ProviderUnavailable
from app.providers.base import Generation, reported_usage, timeout_for

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: NonBlank


class Choice(BaseModel):
    message: AssistantMessage


class Completion(BaseModel):
    model: NonBlank
    choices: list[Choice] = Field(min_length=1)
    # The usage object is optional in practice. reported_usage drops malformed counts.
    usage: Any = None


class ModelEntry(BaseModel):
    id: NonBlank


class ModelList(BaseModel):
    data: list[ModelEntry]


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client = client
        self.settings = settings

    async def _request(self, method: str, path: str, payload: dict | None = None) -> httpx.Response:
        limit = timeout_for(self.settings.timeout_seconds)
        try:
            async with asyncio.timeout(limit):
                response = await self.client.request(method, path, json=payload, timeout=limit)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderTimeout() from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailable() from exc
        except httpx.RequestError as exc:
            raise ProviderFailure() from exc

        if path == "chat/completions" and response.status_code == 404:
            raise ModelMissing()
        if not response.is_success:
            raise ProviderFailure()
        return response

    async def generate(self, objective: str) -> Generation:
        return await self._chat(objective)

    async def generate_structured(self, prompt: str, schema: dict) -> Generation:
        return await self._chat(prompt, schema)

    async def _chat(self, prompt: str, schema: dict | None = None) -> Generation:
        payload: dict = {
            "model": self.settings.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "max_tokens": self.settings.max_generation_tokens,
        }
        if self.settings.thinking_mode == "off":
            # Thinking models can spend the whole budget before answering. Not every server accepts this value,
            # so it is sent only when configured.
            payload["reasoning_effort"] = "none"
        if schema is not None:
            # The server constrains decoding to the schema. Greedy decoding keeps copied values intact.
            payload["response_format"] = {"type": "json_schema",
                                          "json_schema": {"name": "response", "schema": schema, "strict": True}}
            payload["temperature"] = 0
        response = await self._request("POST", "chat/completions", payload)
        try:
            reply = Completion.model_validate_json(response.content)
        except ValidationError as exc:
            raise ProviderFailure() from exc
        content = reply.choices[0].message.content
        if "<think>" in content.casefold() or "</think>" in content.casefold():
            raise ProviderFailure()
        usage = reply.usage if isinstance(reply.usage, dict) else {}
        return Generation(text=content, model=reply.model,
                          usage=reported_usage(usage.get("prompt_tokens"), usage.get("completion_tokens")))

    async def has_model(self) -> bool:
        response = await self._request("GET", "models")
        try:
            models = ModelList.model_validate_json(response.content)
        except ValidationError as exc:
            raise ProviderFailure() from exc
        model = self.settings.model
        return any(entry.id in {model, f"{model}:latest"} for entry in models.data)
