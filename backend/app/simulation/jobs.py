"""
Asynchronous simulation jobs.

A 10,000-race Monte Carlo takes seconds, not milliseconds. Holding an HTTP
request open for it would block a worker and give the frontend nothing to show
but a spinner. So simulations run on a background thread and the API returns a
job id immediately; the client polls for progress and collects the result when
it is ready.

Why threads rather than a task queue: the workload is NumPy, which releases the
GIL for the array operations that dominate the runtime, so a thread genuinely
runs in parallel with the event loop. That keeps the whole platform to a single
process with no broker to deploy -- which matters a great deal for a project
that must run immediately after checkout. The `JobRegistry` interface is narrow
enough that swapping in Celery or RQ later means implementing four methods.

Results are held in memory with a TTL and a bounded count. A completed job is
retained so the client can fetch it after polling; a stale one is evicted so a
long-running server does not accumulate megabytes of finishing-position arrays.
"""

from __future__ import annotations

import threading
import time
import traceback
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

JobStatus = Literal["QUEUED", "RUNNING", "COMPLETE", "FAILED", "CANCELLED"]


@dataclass
class Job:
    """One unit of background work and everything a caller can observe."""

    id: str
    kind: str
    status: JobStatus = "QUEUED"
    progress: float = 0.0
    completed: int = 0
    total: int = 0
    message: str | None = None
    error: str | None = None
    error_code: str | None = None
    result: Any = None
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def elapsed_s(self) -> float | None:
        if self.started_at is None:
            return None
        end = self.finished_at if self.finished_at is not None else time.time()
        return end - self.started_at

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def as_progress(self) -> dict:
        return {
            "job_id": self.id,
            "status": self.status,
            "progress": round(self.progress, 4),
            "completed": self.completed,
            "total": self.total,
            "message": self.message,
            "error": (
                {
                    "code": self.error_code or "SIMULATION_FAILED",
                    "message": self.error,
                    "resource": f"jobs/{self.id}",
                    "hint": "Check the simulation parameters and try again.",
                }
                if self.error
                else None
            ),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_s": round(self.elapsed_s, 3) if self.elapsed_s is not None else None,
        }


class JobRegistry:
    """
    Thread-safe registry of background jobs.

    Bounded in both count and age so memory cannot grow without limit.
    """

    def __init__(self, max_jobs: int = 64, retention_s: int = 3600) -> None:
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._lock = threading.Lock()
        self._max_jobs = max_jobs
        self._retention_s = retention_s

    def _evict(self) -> None:
        """Drop finished jobs past their TTL, then oldest-first over capacity."""
        now = time.time()
        stale = [
            job_id
            for job_id, job in self._jobs.items()
            if job.finished_at is not None and now - job.finished_at > self._retention_s
        ]
        for job_id in stale:
            self._jobs.pop(job_id, None)

        while len(self._jobs) > self._max_jobs:
            for job_id, job in list(self._jobs.items()):
                if job.status in ("COMPLETE", "FAILED", "CANCELLED"):
                    self._jobs.pop(job_id, None)
                    break
            else:
                # Every job is still running: leave them alone rather than
                # evicting work in progress.
                break

    def create(self, kind: str, total: int = 0) -> Job:
        job = Job(id=str(uuid.uuid4()), kind=kind, total=total)
        with self._lock:
            self._jobs[job.id] = job
            self._evict()
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, limit: int = 20) -> list[Job]:
        with self._lock:
            return list(reversed(list(self._jobs.values())))[:limit]

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status in ("COMPLETE", "FAILED", "CANCELLED"):
                return False
            job._cancel.set()
            job.status = "CANCELLED"
            job.finished_at = time.time()
            return True

    def submit(self, job: Job, work: Callable[[Job], Any]) -> Job:
        """
        Run `work` on a daemon thread, recording progress and outcome.

        `work` receives the job so it can report progress and check for
        cancellation. Any exception is captured onto the job rather than
        killing the thread silently -- a failed simulation must surface as a
        failed simulation, not as a request that never completes.
        """

        def runner() -> None:
            job.status = "RUNNING"
            job.started_at = time.time()
            try:
                job.result = work(job)
                if job.cancelled():
                    job.status = "CANCELLED"
                else:
                    job.status = "COMPLETE"
                    job.progress = 1.0
            except Exception as exc:  # noqa: BLE001 - surfaced to the caller
                job.status = "FAILED"
                job.error = f"{type(exc).__name__}: {exc}"
                job.error_code = "SIMULATION_FAILED"
                job.message = "Simulation failed"
                traceback.print_exc()
            finally:
                job.finished_at = time.time()

        thread = threading.Thread(target=runner, name=f"job-{job.id[:8]}", daemon=True)
        thread.start()
        return job


registry = JobRegistry()


def report_progress(job: Job, fraction: float, completed: int = 0, message: str | None = None):
    """Progress callback helper passed into the simulation engines."""
    job.progress = max(0.0, min(1.0, float(fraction)))
    if completed:
        job.completed = completed
    if message:
        job.message = message
