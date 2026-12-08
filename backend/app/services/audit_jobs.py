"""In-process async audit job store.

NOTE: jobs live in this process only. A service restart loses all jobs and a
multi-worker deployment does NOT share jobs. Production must migrate to
Redis/Celery or the host project's task system. Job bodies are released on
completion/cancel/expiry and never written to logs.
"""
from __future__ import annotations

import asyncio
import time
import uuid

from app.config import get_settings
from app.services.audit_service import run_chunked_audit

_QUEUED = "queued"
_RUNNING = "running"
_COMPLETED = "completed"
_PARTIAL = "partial_failed"
_FAILED = "failed"
_CANCELLED = "cancelled"


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def _purge_expired(self) -> None:
        settings = get_settings()
        now = time.time()
        for job_id in list(self._jobs):
            job = self._jobs[job_id]
            finished = job.get("finishedAt")
            if finished is not None and now - finished > settings.audit_job_ttl_seconds:
                self._jobs.pop(job_id, None)
                self._tasks.pop(job_id, None)

    def create(self, content: str) -> dict:
        self._purge_expired()
        settings = get_settings()
        if len(self._jobs) >= settings.audit_job_max_count:
            raise RuntimeError("任务数已达上限，请稍后再试。")
        job_id = uuid.uuid4().hex
        job = {
            "jobId": job_id,
            "status": _QUEUED,
            "content": content,
            "totalChunks": 0,
            "completedChunks": 0,
            "failedChunks": 0,
            "progress": 0.0,
            "result": None,
            "createdAt": time.time(),
            "finishedAt": None,
        }
        self._jobs[job_id] = job
        self._tasks[job_id] = asyncio.get_running_loop().create_task(
            self._run(job_id)
        )
        return self.view(job_id)

    async def _run(self, job_id: str) -> None:
        job = self._jobs[job_id]
        job["status"] = _RUNNING
        try:
            response, meta = await run_chunked_audit(job["content"])
            job["totalChunks"] = meta["totalChunks"]
            job["completedChunks"] = meta["completedChunks"]
            job["failedChunks"] = meta["failedChunks"]
            job["progress"] = 1.0
            job["result"] = response
            job["status"] = _PARTIAL if meta["failedChunks"] else _COMPLETED
        except asyncio.CancelledError:
            job["status"] = _CANCELLED
            raise
        except Exception:  # noqa: BLE001
            job["status"] = _FAILED
        finally:
            job["finishedAt"] = time.time()
            job["content"] = None  # release body

    def view(self, job_id: str) -> dict | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        return {
            "jobId": job["jobId"],
            "status": job["status"],
            "totalChunks": job["totalChunks"],
            "completedChunks": job["completedChunks"],
            "failedChunks": job["failedChunks"],
            "progress": job["progress"],
            "result": job["result"],
        }

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None:
            return False
        task = self._tasks.get(job_id)
        if task is not None and not task.done():
            task.cancel()
        job["status"] = _CANCELLED
        job["finishedAt"] = time.time()
        job["content"] = None
        return True


job_store = JobStore()
