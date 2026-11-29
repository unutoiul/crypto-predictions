"""Background jobs: every long operation (downloads, studies, trainings, backtests, the desk set-up) runs as one.

Start a job through its own route, then poll ``/api/jobs/{id}`` for progress and log lines.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from crypto_compare.jobs import JobManager

router = APIRouter()
jobs = JobManager()


@router.get("")
def list_jobs(kind: str | None = Query(None, description="download, study, patterns, strategy or desk")):
    items = jobs.list(kind)
    return {"jobs": items, "active": sum(j["status"] in ("queued", "running") for j in items)}


@router.get("/{job_id}")
def get_job(job_id: str, logs_after: int = Query(0, ge=0, description="Skip this many log lines")):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found (jobs are kept in memory until the server restarts)")
    job["log_count"] = len(job["logs"])
    job["logs"] = job["logs"][logs_after:]
    return job
