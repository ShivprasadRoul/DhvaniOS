"""Worker registry and cluster capacity (for load balancers and autoscalers)."""

from __future__ import annotations

from pydantic import BaseModel


class WorkerRead(BaseModel):
    id: str
    url: str
    capacity: int
    active: int
    """Calls running now."""
    reserved: int
    """Sessions created for this worker whose client hasn't connected yet."""
    in_use: int
    free: int
    draining: bool


class ClusterRead(BaseModel):
    workers: list[WorkerRead]
    capacity: int
    """Slots on workers that take new sessions (draining ones excluded)."""
    in_use: int
    """Live plus reserved sessions on every worker: the number to autoscale on."""
    free: int
    utilization: float
    """in_use / capacity (1.0 when there is no capacity)."""
