"""FastAPI app factory. Run with (the selector loop is needed by psycopg on Windows):
uv run uvicorn app.main:create_app --factory --loop asyncio:SelectorEventLoop
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI
from redis.asyncio import Redis

from app.api import admin, auth, chat, documents, health, projects
from app.api import settings as settings_api
from app.core.config import WEAK_JWT_SECRETS, Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, get_logger, log_event
from app.db.session import create_engine, create_sessionmaker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level, settings.app_env)
        secret = settings.jwt_secret.get_secret_value()
        if settings.app_env != "test" and (secret in WEAK_JWT_SECRETS or len(secret) < 32):
            # prod refuses to start (config validator); dev only warns, but anyone who knows the
            # default could forge a login token, so say it loudly
            log_event(
                get_logger("security"),
                "weak_jwt_secret",
                level=30,
                hint="set JWT_SECRET to a random 32+ character string in .env",
            )
        # Shared clients, created once per process. None of these connect until first use.
        app.state.engine = create_engine(settings)
        app.state.sessionmaker = create_sessionmaker(app.state.engine)
        app.state.redis = Redis.from_url(settings.redis_url)
        app.state.http = httpx2.AsyncClient(timeout=10.0)
        app.state.queue = None  # ARQ pool, created on first upload
        app.state.chat = None  # chat runtime (graph, models), created on first chat request
        app.state.thread_locks = {}  # one answer at a time per thread
        try:
            yield
        finally:
            if app.state.chat is not None:
                await app.state.chat.close()
            if app.state.queue is not None:
                await app.state.queue.aclose()
            await app.state.http.aclose()
            await app.state.redis.aclose()
            await app.state.engine.dispose()

    app = FastAPI(title="College RAG Assistant", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    install_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(chat.router, prefix="/api")
    app.include_router(settings_api.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    return app
