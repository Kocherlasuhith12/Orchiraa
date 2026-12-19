import asyncio
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, StringConstraints, ValidationError

from app.core.config import Settings
from app.core.errors import ModelMissing, ProviderFailure, ProviderTimeout, ProviderUnavailable
from app.providers.base import Generation, reported_usage, timeout_for

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: NonBlank


class ChatReply(BaseModel):
    model: NonBlank
    done: Literal[True]
    message: AssistantMessage
    # Ollama's token counts. Either may be absent. Malformed counts are dropped, not fatal: reported_usage checks them.
    prompt_eval_count: Any = None
    eval_count: Any = None


class ModelTag(BaseModel):
    name: NonBlank


class ModelList(BaseModel):
    models: list[ModelTag]


class OllamaProvider:
    name = "ollama"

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

        if path == "/api/chat" and response.status_code == 404:
            raise ModelMissing()
        if not response.is_success:
            raise ProviderFailure()
        return response

    async def generate(self, objective: str) -> Generation:
        return await self._chat(objective)

    async def generate_structured(self, prompt: str, schema: dict) -> Generation:
        return await self._chat(prompt, schema)

    async def _chat(self, objective: str, schema: dict | None = None) -> Generation:
        payload = {
            "model": self.settings.model,
            "messages": [{"role": "user", "content": objective}],
            "stream": False,
            "options": {"num_predict": self.settings.max_generation_tokens},
        }
        if self.settings.thinking_mode != "auto":
            payload["think"] = self.settings.thinking_mode == "on"
        if schema is not None:
            payload["format"] = schema
            # Sampling corrupts copied values in constrained JSON, so decode greedily.
            payload["options"]["temperature"] = 0
            # Keep the generation budget available for constrained JSON.
            payload["think"] = self.settings.thinking_mode == "on"
        response = await self._request("POST", "/api/chat", payload)
        try:
            reply = ChatReply.model_validate_json(response.content)
        except ValidationError as exc:
            raise ProviderFailure() from exc
        content = reply.message.content
        if "<think>" in content.casefold() or "</think>" in content.casefold():
            raise ProviderFailure()
        return Generation(text=content, model=reply.model,
                          usage=reported_usage(reply.prompt_eval_count, reply.eval_count))

    async def has_model(self) -> bool:
        response = await self._request("GET", "/api/tags")
        try:
            tags = ModelList.model_validate_json(response.content)
        except ValidationError as exc:
            raise ProviderFailure() from exc
        # Ollama resolves an untagged model name to the latest tag.
        model = self.settings.model
        return any(tag.name in {model, f"{model}:latest"} for tag in tags.models)
