"""In-process background jobs for the web API.

Long tasks (downloads, analyses, backtests) run in worker threads so HTTP requests return
immediately; the UI polls the job for progress and log lines. Heavy jobs (backtests) run
one at a time so they do not fight over CPU cores; light jobs get their own small pool.
Jobs live in memory only - finished backtests are persisted by the engine under ``reports/``.
"""
from __future__ import annotations

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .utils import utc_now

MAX_LOG_LINES = 500


class JobHandle:
    """Passed to the job function so it can report progress."""

    def __init__(self, manager: "JobManager", job_id: str):
        self._manager, self.id = manager, job_id

    def log(self, message: str) -> None:
        self._manager._append_log(self.id, str(message))

    def progress(self, fraction: float, phase: str = "", detail: str = "") -> None:
        self._manager._update(self.id, progress=round(max(0.0, min(1.0, float(fraction))) * 100, 1),
                              phase=phase, detail=detail)


class JobManager:
    def __init__(self, heavy_workers: int = 1, light_workers: int = 3):
        self._jobs: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()
        self._pools = {
            "heavy": ThreadPoolExecutor(max_workers=heavy_workers, thread_name_prefix="cc-heavy"),
            "light": ThreadPoolExecutor(max_workers=light_workers, thread_name_prefix="cc-light"),
        }

    # ------------------------------------------------------------------ internals
    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            self._jobs[job_id].update(fields)

    def _append_log(self, job_id: str, message: str) -> None:
        with self._lock:
            logs = self._jobs[job_id]["logs"]
            logs.append({"time": utc_now().strftime("%H:%M:%S"), "message": message})
            if len(logs) > MAX_LOG_LINES:
                del logs[: len(logs) - MAX_LOG_LINES]

    def _run(self, job_id: str, fn: Callable[[JobHandle], Any]) -> None:
        handle = JobHandle(self, job_id)
        self._update(job_id, status="running", started_at=utc_now().isoformat(timespec="seconds"))
        try:
            result = fn(handle)
            self._update(job_id, status="completed", progress=100.0, phase="done", result=result,
                         finished_at=utc_now().isoformat(timespec="seconds"))
        except Exception as exc:  # report the failure to the UI instead of losing it in a thread
            self._append_log(job_id, f"failed: {exc}")
            self._update(job_id, status="failed", error=str(exc), traceback=traceback.format_exc(),
                         finished_at=utc_now().isoformat(timespec="seconds"))

    # ------------------------------------------------------------------ public API
    def submit(self, kind: str, title: str, fn: Callable[[JobHandle], Any], *, pool: str = "light",
               meta: dict | None = None) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:10]
        job = {
            "id": job_id, "kind": kind, "title": title, "status": "queued", "progress": 0.0,
            "phase": "queued", "detail": "", "logs": [], "result": None, "error": None,
            "created_at": utc_now().isoformat(timespec="seconds"), "started_at": None, "finished_at": None,
            "meta": meta or {},
        }
        with self._lock:
            self._jobs[job_id] = job
            self._order.append(job_id)
            for old in self._order[:-50]:  # keep the 50 most recent jobs
                if self._jobs.get(old, {}).get("status") in ("completed", "failed"):
                    self._jobs.pop(old, None)
            self._order = [j for j in self._order if j in self._jobs]
        self._pools[pool].submit(self._run, job_id, fn)
        return self.get(job_id)

    def get(self, job_id: str, *, with_logs: bool = True, with_result: bool = True) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            out = {k: v for k, v in job.items() if k not in ("logs", "result", "traceback")}
            if with_logs:
                out["logs"] = list(job["logs"])
            if with_result:
                out["result"] = job["result"]
            return out

    def list(self, kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            ids = list(reversed(self._order))
        jobs = [self.get(i, with_logs=False, with_result=False) for i in ids]
        return [j for j in jobs if j and (kind is None or j["kind"] == kind)]

    def active(self, kind: str | None = None) -> list[dict[str, Any]]:
        return [j for j in self.list(kind) if j["status"] in ("queued", "running")]
