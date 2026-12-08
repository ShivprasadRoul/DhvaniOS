"""Workers: this process's slot in the cluster, draining, and cluster capacity.

    GET  /cluster              capacity and load of every worker (autoscaler metric: in_use)
    GET  /worker               this worker
    POST /worker/drain?wait=1  take no new sessions; with wait, return when its calls are done
    GET  /health/ready         503 while draining, so the load balancer stops sending new work
"""

from __future__ import annotations

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from src.deps import get_manager
from src.schema.workers import ClusterRead, WorkerRead
from src.services.sessions import SessionManager, WorkerInfo

router = APIRouter(tags=["workers"])
Manager = Annotated[SessionManager, Depends(get_manager)]


def _read(w: WorkerInfo) -> WorkerRead:
    return WorkerRead(
        id=w.id, url=w.url, capacity=w.capacity, active=w.active, reserved=w.reserved,
        in_use=w.in_use, free=w.free, draining=w.draining,
    )


@router.get("/cluster", response_model=ClusterRead)
async def cluster(manager: Manager):
    await manager.heartbeat()
    workers = await manager.workers()
    capacity = sum(w.capacity for w in workers if not w.draining)
    in_use = sum(w.in_use for w in workers)
    return ClusterRead(
        workers=[_read(w) for w in workers],
        capacity=capacity,
        in_use=in_use,
        free=sum(w.free for w in workers),
        utilization=round(in_use / capacity, 3) if capacity else 1.0,
    )


@router.get("/worker", response_model=WorkerRead)
async def this_worker(manager: Manager):
    return _read(await manager.this_worker())


@router.post("/worker/drain", response_model=WorkerRead)
async def drain(
    manager: Manager,
    wait: bool = False,
    timeout: Annotated[Optional[float], Query(ge=0)] = None,
):
    """Stop taking sessions. For a Kubernetes preStop hook: `curl -XPOST localhost:8000/worker/drain?wait=1`."""
    await manager.drain(wait=wait, timeout=timeout)
    return _read(await manager.this_worker())


@router.get("/health/ready", tags=["health"])
async def ready(manager: Manager):
    if manager.draining:
        return JSONResponse({"ready": False, "reason": "draining"}, status_code=503)
    return {"ready": True, "worker": manager.worker_id}
