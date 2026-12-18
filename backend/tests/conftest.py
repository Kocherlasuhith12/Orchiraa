import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
import pytest

from app.api.routes import get_provider
from app.core.config import Settings
from app.main import create_app
from app.providers.ollama import OllamaProvider


def pytest_addoption(parser):
    parser.addoption("--live-wikipedia", action="store_true", help="Allow live Wikipedia research integration")
    parser.addoption("--live-ollama", action="store_true", help="Enable real Ollama generation")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--live-ollama"):
        for item in items:
            if item.get_closest_marker("live"):
                item.add_marker(pytest.mark.skip(reason="Enable with --live-ollama"))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def private_database(monkeypatch, tmp_path):
    """Keep every test, including live ones, away from the owner's saved runs."""
    monkeypatch.setenv("ORCHIRAA_DATABASE_PATH", str(tmp_path / "runs" / "test.db"))


@pytest.fixture
def clean_environment(monkeypatch, private_database):
    for key in list(os.environ):
        if key.upper().startswith("ORCHIRAA_") and key.upper() != "ORCHIRAA_DATABASE_PATH":
            monkeypatch.delenv(key)


@pytest.fixture
def api(clean_environment):
    @asynccontextmanager
    async def open_api(handler: Callable | None = None, model="fixture:4b", **config) -> AsyncIterator[httpx.AsyncClient]:
        settings = Settings(_env_file=None, model=model, **config)
        app = create_app(settings)

        def unexpected(request):
            pytest.fail(f"Unexpected provider request to {request.url.path}")

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler or unexpected), base_url="http://ollama.test",
        ) as upstream:
            provider = OllamaProvider(upstream, settings)
            app.dependency_overrides[get_provider] = lambda: provider
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://api.test",
            ) as client:
                yield client
    return open_api
