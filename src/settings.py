"""API settings from the environment (12-factor; no config files)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./dhvani.db")
    # Accept plain Postgres URLs (as docker/Heroku-style envs give them) and use the async driver.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


def _ice_servers() -> list[str]:
    return [u.strip() for u in os.getenv("ICE_SERVERS", "").split(",") if u.strip()]


@dataclass
class Settings:
    database_url: str = field(default_factory=_database_url)
    redis_url: str | None = field(default_factory=lambda: os.getenv("REDIS_URL") or None)
    ice_servers: list[str] = field(default_factory=_ice_servers)
    """STUN/TURN URLs offered to WebRTC clients, e.g. "stun:stun.l.google.com:19302"."""
    max_sessions: int = field(default_factory=lambda: int(os.getenv("MAX_SESSIONS", "20")))
    """Concurrent voice sessions per API process."""
    idle_timeout_secs: float = field(default_factory=lambda: float(os.getenv("SESSION_IDLE_TIMEOUT_SECS", "300")))
    session_state_ttl_secs: int = field(default_factory=lambda: int(os.getenv("SESSION_STATE_TTL_SECS", "3600")))
    default_workspace: str = field(default_factory=lambda: os.getenv("DEFAULT_WORKSPACE", "default"))
    cors_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    )
    serve_client: bool = field(default_factory=lambda: os.getenv("SERVE_CLIENT", "1") != "0")
    """Mount Pipecat's prebuilt browser client at /client (dev/testing)."""
