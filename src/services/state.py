"""Ephemeral runtime state: live sessions, the worker registry, slot reservations.

Redis when REDIS_URL is set, so every API process sees every live session and
every worker; an in-memory store otherwise (single process, local dev, tests).
Postgres stays the record of truth; this is only what is happening right now.

Workers (API processes that run calls) heartbeat a hash that expires after
`ttl_secs`, so a crashed worker drops out on its own. A session that has been
given to a worker but has not connected yet holds a *reservation* on it, which
also expires, so a client that never connects frees its slot.
"""

from __future__ import annotations

import time
from typing import Any, Optional, Protocol

KEY = "dhvani:session:{}"
ACTIVE = "dhvani:sessions:active"
WORKER = "dhvani:worker:{}"
WORKERS = "dhvani:workers"
RESERVED = "dhvani:worker:{}:reserved"


class LiveStateStore(Protocol):
    async def put(self, session_id: str, fields: dict[str, Any]) -> None: ...

    async def get(self, session_id: str) -> Optional[dict[str, Any]]: ...

    async def delete(self, session_id: str) -> None: ...

    async def active_ids(self) -> list[str]: ...

    async def put_worker(self, worker_id: str, fields: dict[str, Any], ttl_secs: float) -> None: ...

    async def remove_worker(self, worker_id: str) -> None: ...

    async def workers(self) -> list[dict[str, str]]:
        """Workers whose heartbeat has not expired, each with its "id"."""
        ...

    async def reserve(self, worker_id: str, session_id: str, ttl_secs: float) -> None: ...

    async def release(self, worker_id: str, session_id: str) -> None: ...

    async def reserved(self, worker_id: str) -> int:
        """Reservations on this worker that have not expired."""
        ...

    async def close(self) -> None: ...


def _stamp(fields: dict[str, Any]) -> dict[str, str]:
    return {k: str(v) for k, v in {**fields, "updated_at": time.time()}.items() if v is not None}


class MemoryStateStore:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, str]] = {}
        self._workers: dict[str, tuple[dict[str, str], float]] = {}
        self._reserved: dict[str, dict[str, float]] = {}

    async def put(self, session_id: str, fields: dict[str, Any]) -> None:
        self._data.setdefault(session_id, {}).update(_stamp(fields))

    async def get(self, session_id: str) -> Optional[dict[str, Any]]:
        data = self._data.get(session_id)
        return dict(data) if data else None

    async def delete(self, session_id: str) -> None:
        self._data.pop(session_id, None)

    async def active_ids(self) -> list[str]:
        return list(self._data)

    async def put_worker(self, worker_id: str, fields: dict[str, Any], ttl_secs: float) -> None:
        self._workers[worker_id] = (_stamp(fields), time.time() + ttl_secs)

    async def remove_worker(self, worker_id: str) -> None:
        self._workers.pop(worker_id, None)
        self._reserved.pop(worker_id, None)

    async def workers(self) -> list[dict[str, str]]:
        now = time.time()
        for wid in [w for w, (_, exp) in self._workers.items() if exp <= now]:
            del self._workers[wid]
        return [{**fields, "id": wid} for wid, (fields, _) in sorted(self._workers.items())]

    async def reserve(self, worker_id: str, session_id: str, ttl_secs: float) -> None:
        self._reserved.setdefault(worker_id, {})[session_id] = time.time() + ttl_secs

    async def release(self, worker_id: str, session_id: str) -> None:
        self._reserved.get(worker_id, {}).pop(session_id, None)

    async def reserved(self, worker_id: str) -> int:
        now = time.time()
        held = self._reserved.get(worker_id, {})
        for sid in [s for s, exp in held.items() if exp <= now]:
            del held[sid]
        return len(held)

    async def close(self) -> None:
        self._data.clear()
        self._workers.clear()
        self._reserved.clear()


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

    async def put_worker(self, worker_id: str, fields: dict[str, Any], ttl_secs: float) -> None:
        key = WORKER.format(worker_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=_stamp(fields))
            pipe.pexpire(key, int(ttl_secs * 1000))
            pipe.sadd(WORKERS, worker_id)
            await pipe.execute()

    async def remove_worker(self, worker_id: str) -> None:
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.delete(WORKER.format(worker_id), RESERVED.format(worker_id))
            pipe.srem(WORKERS, worker_id)
            await pipe.execute()

    async def workers(self) -> list[dict[str, str]]:
        out, gone = [], []
        for wid in sorted(await self.redis.smembers(WORKERS)):
            fields = await self.redis.hgetall(WORKER.format(wid))
            if fields:
                out.append({**fields, "id": wid})
            else:
                gone.append(wid)  # heartbeat expired: crashed or killed
        if gone:
            await self.redis.srem(WORKERS, *gone)
        return out

    async def reserve(self, worker_id: str, session_id: str, ttl_secs: float) -> None:
        key = RESERVED.format(worker_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.zadd(key, {session_id: time.time() + ttl_secs})
            pipe.pexpire(key, int(ttl_secs * 2000))
            await pipe.execute()

    async def release(self, worker_id: str, session_id: str) -> None:
        await self.redis.zrem(RESERVED.format(worker_id), session_id)

    async def reserved(self, worker_id: str) -> int:
        key = RESERVED.format(worker_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, "-inf", time.time())
            pipe.zcard(key)
            _, count = await pipe.execute()
        return int(count)

    async def close(self) -> None:
        await self.redis.aclose()
