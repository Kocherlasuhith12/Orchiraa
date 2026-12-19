from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI

from app.api.boundary import ApiCors, RequestBoundary, register_handlers
from app.api.accounts import router as accounts_router
from app.api.routes import router
from app.api.studio import router as studio_router
from app.storage.accounts import AccountStore
from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.telemetry import configure_telemetry, flush_telemetry
from app.core.limits import ModelSlots, RateLimit, SignInGuard, VisitorQuota
from app.core.security import Credentials
from app.providers.factory import build_provider, provider_client
from app.providers.embeddings import build_embedder
from app.services.knowledge import KnowledgeBase
from app.services.runs import RunManager
from app.storage.knowledge import KnowledgeStore
from app.storage.runs import RunStore


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    if config.api_token is None:
        raise RuntimeError("Set ORCHIRAA_API_TOKEN to a random value of at least 32 characters. See the README.")
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with provider_client(config) as client:
            app.state.provider = build_provider(client, config)
            store = RunStore(config.database_path, config.runs_max_saved)
            app.state.accounts = AccountStore(store.db, config.audit_max_events)
            app.state.knowledge = KnowledgeBase(
                KnowledgeStore(store.db, config.knowledge_max_documents, config.knowledge_max_chunks),
                build_embedder(client, config), config)
            app.state.runs = RunManager(store, config, app.state.model_slots, app.state.knowledge)
            try:
                yield
            finally:
                # Stop background runs while their HTTP client is still open.
                await app.state.runs.close()
                flush_telemetry()

    # Docs off removes the routes entirely. Admin keeps them, and the boundary admits only administrators.
    shown = config.docs_mode != "off"
    app = FastAPI(title="Orchiraa", version=version("orchiraa"), lifespan=lifespan, redoc_url=None,
                  docs_url="/docs" if shown else None, openapi_url="/openapi.json" if shown else None)
    configure_telemetry(config, app.version)
    app.state.settings = config
    app.state.credentials = Credentials(config.api_token, config.session_hours * 3600)
    app.state.rate_limit = RateLimit(config.rate_limit_per_minute)
    app.state.sign_in_guard = SignInGuard(config.sign_in_attempts, config.sign_in_window_minutes * 60)
    app.state.model_slots = ModelSlots(config.model_max_active)
    app.state.visitor_quota = VisitorQuota(config.visitor_runs_per_hour)
    register_handlers(app)
    app.include_router(router)
    app.include_router(accounts_router)
    app.include_router(studio_router)
    app.add_middleware(RequestBoundary, settings=config)
    if config.cors_origins:
        app.add_middleware(ApiCors, allow_origins=config.cors_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
                           expose_headers=["X-Request-ID", "Retry-After"])
    return app
