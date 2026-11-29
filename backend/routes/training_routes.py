"""
Model Training Routes
Thin layer over the research engine: starting a training job runs the full protocol
(train the entry / hold classifiers, pick thresholds in-sample, backtest out-of-sample)
through the same job queue as /api/research/backtest.
"""
from typing import List, Literal, Optional
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from crypto_compare import runs
from routes import research_routes
from routes.research_routes import BacktestRequest, launch_backtest

router = APIRouter()
logger = logging.getLogger(__name__)


class TrainingRequest(BaseModel):
    regimes: List[str] = Field(default_factory=lambda: ["bull"], description="Market regimes to train on")
    selection: Optional[Literal["in_sample", "validation"]] = None
    feature_set: Optional[Literal["paper", "extended"]] = None
    controls: Optional[List[str]] = Field(None, description="Controls to run; [] trains the baseline only")


def _as_training_job(job: dict) -> dict:
    """Job record with the field names the training endpoints have always used."""
    return {
        'job_id': job['id'],
        'status': job['status'],
        'progress': job['progress'],
        'phase': job['phase'],
        'current': job['detail'],
        'regimes': job['meta'].get('regimes', []),
        'symbols': job['meta'].get('symbols', []),
        'started_at': job['started_at'] or job['created_at'],
        'completed_at': job['finished_at'],
        'error': job['error'],
        'logs': [f"[{line['time']}] {line['message']}" for line in job.get('logs', [])],
        'result': job.get('result'),
    }


@router.post("/start", status_code=202)
def start_training(req: TrainingRequest):
    """
    Start a training + backtest job

    - **regimes**: market regimes from the research config (default: bull)
    - **selection**: how thresholds are chosen (in_sample as in the paper, or validation)
    - **feature_set**: paper (two lagged returns) or extended
    """
    job = launch_backtest(BacktestRequest(regimes=req.regimes, selection=req.selection,
                                          feature_set=req.feature_set, controls=req.controls))
    logger.info(f"Training job {job['id']} queued for {', '.join(req.regimes)}")
    return {
        'job_id': job['id'],
        'status': job['status'],
        'message': f"Training job created for {', '.join(req.regimes)}",
        'check_status_at': f"/api/training/status/{job['id']}"
    }


@router.get("/status/{job_id}")
def get_training_status(job_id: str):
    """Get status of a training job"""
    job = research_routes.jobs.get(job_id)
    if job is None or job['kind'] != 'backtest':
        raise HTTPException(status_code=404, detail="Training job not found")
    return _as_training_job(job)


@router.get("/status")
def get_all_training_jobs():
    """Get all training jobs"""
    items = [_as_training_job(research_routes.jobs.get(j['id'])) for j in research_routes.jobs.list('backtest')]
    return {'jobs': items, 'count': len(items)}


@router.get("/models")
def list_trained_models():
    """List all trained models (one entry / hold pair per coin and regime)"""
    models = runs.list_models()
    return {'models': models, 'count': len(models)}


@router.delete("/models/{run_id}")
def delete_models(run_id: str):
    """Delete a run together with the models it trained"""
    if not runs.delete_run(run_id):
        raise HTTPException(status_code=404, detail="Run not found")
    logger.info(f"Deleted run {run_id}")
    return {'success': True, 'message': f'Deleted run {run_id}'}
