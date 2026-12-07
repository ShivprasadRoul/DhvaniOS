"""Ephemeral per-session runtime state (status, last activity, which process runs it).

Redis when REDIS_URL is set, so any API process can see every live session;
an in-memory store otherwise (single process, local dev, tests). Postgres stays
the record of truth; this is only what is happening right now.
"""

from __future__ import annotations

import time
from typing import Any, Optional, Protocol

KEY = "dhvani:session:{}"
ACTIVE = "dhvani:sessions:active"


class LiveStateStore(Protocol):
    async def put(self, session_id: str, fields: dict[str, Any]) -> None: ...

    async def get(self, session_id: str) -> Optional[dict[str, Any]]: ...

    async def delete(self, session_id: str) -> None: ...

    async def active_ids(self) -> list[str]: ...

    async def close(self) -> None: ...


def _stamp(fields: dict[str, Any]) -> dict[str, str]:
    return {k: str(v) for k, v in {**fields, "updated_at": time.time()}.items() if v is not None}


class MemoryStateStore:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, str]] = {}

    async def put(self, session_id: str, fields: dict[str, Any]) -> None:
        self._data.setdefault(session_id, {}).update(_stamp(fields))

    async def get(self, session_id: str) -> Optional[dict[str, Any]]:
        data = self._data.get(session_id)
        return dict(data) if data else None

    async def delete(self, session_id: str) -> None:
        self._data.pop(session_id, None)

    async def active_ids(self) -> list[str]:
        return list(self._data)

    async def close(self) -> None:
        self._data.clear()


class RedisStateStore:
    """One hash per session (expires after `ttl_secs` without updates) plus a set of live ids."""

    def __init__(self, client: Any, *, ttl_secs: int = 3600):
        self.redis = client
        self.ttl = ttl_secs

    @classmethod
    def from_url(cls, url: str, *, ttl_secs: int = 3600) -> "RedisStateStore":
        from redis.asyncio import Redis

        return cls(Redis.from_url(url, decode_responses=True), ttl_secs=ttl_secs)

    async def put(self, session_id: str, fields: dict[str, Any]) -> None:
        key = KEY.format(session_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=_stamp(fields))
            pipe.expire(key, self.ttl)
            pipe.sadd(ACTIVE, session_id)
            await pipe.execute()

    async def get(self, session_id: str) -> Optional[dict[str, Any]]:
        data = await self.redis.hgetall(KEY.format(session_id))
        return data or None

    async def delete(self, session_id: str) -> None:
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.delete(KEY.format(session_id))
            pipe.srem(ACTIVE, session_id)
            await pipe.execute()

    async def active_ids(self) -> list[str]:
        ids = sorted(await self.redis.smembers(ACTIVE))
        live = [i for i in ids if await self.redis.exists(KEY.format(i))]
        stale = set(ids) - set(live)  # hashes that expired (e.g. a crashed process)
        if stale:
            await self.redis.srem(ACTIVE, *stale)
        return live

    async def close(self) -> None:
        await self.redis.aclose()
