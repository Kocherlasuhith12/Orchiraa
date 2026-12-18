import httpx

from app.core.config import Settings
from app.providers.base import ModelProvider
from app.providers.ollama import OllamaProvider
from app.providers.openai_compatible import OpenAICompatibleProvider


def provider_client(settings: Settings) -> httpx.AsyncClient:
    """The HTTP client for the configured provider. Proxies from the environment are ignored."""
    if settings.provider == "ollama":
        return httpx.AsyncClient(base_url=str(settings.ollama_url), timeout=settings.timeout_seconds, trust_env=False)
    headers = {}
    if settings.openai_api_key is not None:
        headers["Authorization"] = f"Bearer {settings.openai_api_key.get_secret_value()}"
    # A trailing slash keeps the /v1 path when requests use relative paths.
    base = str(settings.openai_url).rstrip("/") + "/"
    return httpx.AsyncClient(base_url=base, timeout=settings.timeout_seconds, trust_env=False, headers=headers)


def build_provider(client: httpx.AsyncClient, settings: Settings) -> ModelProvider:
    if settings.provider == "ollama":
        return OllamaProvider(client, settings)
    return OpenAICompatibleProvider(client, settings)
