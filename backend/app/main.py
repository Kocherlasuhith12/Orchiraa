from contextlib import asynccontextmanager
from importlib.metadata import version

import httpx
from fastapi import FastAPI

from app.api.boundary import ApiCors, RequestBoundary, register_handlers
from app.api.routes import router
from app.core.config import Settings
from app.core.logging import configure_logging
from app.providers.ollama import OllamaProvider


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            base_url=str(config.ollama_url), timeout=config.timeout_seconds, trust_env=False,
        ) as client:
            app.state.provider = OllamaProvider(client, config)
            yield

    app = FastAPI(title="Orchiraa", version=version("orchiraa"), lifespan=lifespan)
    app.state.settings = config
    register_handlers(app)
    app.include_router(router)
    app.add_middleware(RequestBoundary, settings=config)
    if config.cors_origins:
        app.add_middleware(ApiCors, allow_origins=config.cors_origins,
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                           expose_headers=["X-Request-ID"])
    return app
