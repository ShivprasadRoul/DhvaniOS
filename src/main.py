"""DhvaniOS API.

    uv run uvicorn src.main:app --reload            # SQLite + in-memory state
    docker compose up -d postgres redis             # then set DATABASE_URL / REDIS_URL

Docs at /docs. Try an agent in the browser at /agents/{agent_id}/client.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from loguru import logger
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "dev" / "dev.env")  # local keys; never overrides real env vars
load_dotenv(ROOT / ".env")

from src.db import init_db, make_engine  # noqa: E402
from src.routers import agents, client, sessions, workers  # noqa: E402
from src.services.sessions import Runner, SessionManager  # noqa: E402
from src.services.state import LiveStateStore, MemoryStateStore, RedisStateStore  # noqa: E402
from src.settings import Settings  # noqa: E402
from src.telemetry import setup_tracing  # noqa: E402


def create_app(
    settings: Optional[Settings] = None,
    *,
    state: Optional[LiveStateStore] = None,
    runner: Optional[Runner] = None,
    secrets: Optional[dict[str, str]] = None,
    http: Optional[httpx.AsyncClient] = None,
) -> FastAPI:
    """Build the app. Tests inject `state`, a fake `runner`, `secrets` and the `http`
    client workers use to forward requests to each other."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from sqlalchemy.ext.asyncio import async_sessionmaker

        engine = make_engine(settings.database_url)
        await init_db(engine)
        store = state or (
            RedisStateStore.from_url(settings.redis_url, ttl_secs=settings.session_state_ttl_secs)
            if settings.redis_url
            else MemoryStateStore()
        )
        app.state.settings = settings
        app.state.engine = engine
        app.state.db = async_sessionmaker(engine, expire_on_commit=False)
        kwargs = {"runner": runner} if runner else {}
        manager = app.state.manager = SessionManager(
            app.state.db, store, settings, secrets=secrets, enable_tracing=setup_tracing(), http=http, **kwargs
        )
        await manager.start_registry()
        logger.info(
            f"DhvaniOS API ready: worker={manager.worker_id}, db={engine.url.get_backend_name()}, "
            f"state={'redis' if settings.redis_url and state is None else 'memory'}"
        )
        if manager.tokens.generated and settings.worker_url:
            logger.warning("SESSION_TOKEN_SECRET isn't set: workers won't accept each other's session tokens")
        if settings.redis_url and not settings.worker_url:
            logger.warning("REDIS_URL is set but WORKER_URL isn't: other workers can't send this one sessions")
        try:
            yield
        finally:
            await app.state.manager.shutdown()
            await store.close()
            await engine.dispose()

    app = FastAPI(title="DhvaniOS", version="0.1.0", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
        )
    app.include_router(agents.router)
    app.include_router(sessions.router)
    app.include_router(client.router)
    app.include_router(workers.router)

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(url="/docs")

    @app.get("/health", tags=["health"])
    async def health():
        checks = {"database": "ok", "state": "ok"}
        try:
            async with app.state.db() as db:
                await db.execute(text("SELECT 1"))
        except Exception as e:
            checks["database"] = f"error: {e}"
        try:
            await app.state.manager.state.active_ids()
        except Exception as e:
            checks["state"] = f"error: {e}"
        ok = all(v == "ok" for v in checks.values())
        return {"status": "ok" if ok else "degraded", "live_sessions": app.state.manager.active_count, **checks}

    if settings.serve_client:
        try:
            from pipecat_ai_prebuilt.frontend import PipecatPrebuiltUI

            app.mount("/client", PipecatPrebuiltUI)
        except ImportError:
            logger.warning("Prebuilt browser client not installed; /client is unavailable")

    return app


app = create_app()
