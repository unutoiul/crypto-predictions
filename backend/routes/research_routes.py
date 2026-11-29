"""Research engine routes: data sets, lead-lag analysis, backtests, runs, live signals.

Long operations are started as background jobs; poll ``/api/research/jobs/{id}``.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

import settings
from crypto_compare import __version__, data_loader, runs
from crypto_compare.config import KNOWN_CONTROLS, all_symbols, custom_regime, deep_merge, get_regime, load_config
from crypto_compare.jobs import JobHandle, JobManager
from crypto_compare.utils import base_asset, read_json, reports_dir, to_jsonable

router = APIRouter()
logger = logging.getLogger(__name__)
jobs = JobManager()


# --------------------------------------------------------------------------- request models
class DownloadRequest(BaseModel):
    regimes: list[str] = Field(default_factory=list, description="Regime names from the config")
    symbols: list[str] | None = Field(None, description="Base assets; default is the configured universe")
    start: str | None = Field(None, description="YYYY-MM-DD, used when no regime is given")
    end: str | None = None
    force: bool = False
    from_listing: bool = Field(False, description="Start each symbol at its first day on Binance (or at start, if later)")


class AnalyzeRequest(BaseModel):
    regime: str | None = None
    start: str | None = None
    end: str | None = None
    symbols: list[str] | None = None
    with_var: bool = True
    n_boot: int = Field(100, ge=0, le=500)


class BacktestRequest(BaseModel):
    mode: Literal["regimes", "walk_forward"] = "regimes"
    regimes: list[str] = Field(default_factory=list)
    start: str | None = Field(None, description="Walk-forward range start (YYYY-MM-DD)")
    end: str | None = None
    selection: Literal["in_sample", "validation"] | None = None
    feature_set: Literal["paper", "extended"] | None = None
    fee_rate: float | None = Field(None, ge=0, lt=0.05)
    controls: list[str] | None = Field(None, description="Subset of controls to run; [] disables them")
    run_id: str | None = Field(None, description="Reuse the id of an interrupted run to resume it")
    config: dict[str, Any] | None = Field(None, description="Advanced: raw overrides for config/default.yaml")


# --------------------------------------------------------------------------- helpers
def _config(overrides: dict | None = None) -> dict:
    try:
        return load_config(overrides=overrides)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"invalid configuration: {exc}")


def _regime(cfg: dict, name: str) -> dict:
    try:
        return get_regime(cfg, name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\""))


def _span(cfg: dict, regime: str | None, start: str | None, end: str | None) -> dict:
    if regime:
        return _regime(cfg, regime)
    if start and end:
        try:
            span = custom_regime(f"{start}_{end}", start, end)
        except ValueError:
            raise HTTPException(status_code=400, detail="dates must be YYYY-MM-DD")
        if span["end"] < span["start"]:
            raise HTTPException(status_code=400, detail="end must not be before start")
        return span
    raise HTTPException(status_code=400, detail="give a regime name or both start and end")


def _job_or_404(job_id: str) -> dict:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found (jobs are kept in memory until the server restarts)")
    return job


def _run_dir_or_404(run_id: str) -> Path:
    path = runs.run_dir(run_id)
    if path is None:
        raise HTTPException(status_code=404, detail="run not found")
    return path


# --------------------------------------------------------------------------- configuration and data
@router.get("/config")
async def get_config():
    """Defaults the engine runs with: universe, thresholds grid, fee, scenarios, exit rules."""
    cfg = _config()
    return {
        "engine_version": __version__,
        "leader": cfg["leader"], "quote": cfg["quote"], "universe": cfg["universe"],
        "symbols": all_symbols(cfg), "fee_rate": cfg["fee_rate"], "grid": cfg["grid"],
        "split": cfg["split"], "selection": cfg["selection"], "model": cfg["model"],
        "controls": cfg["controls"], "known_controls": list(KNOWN_CONTROLS),
        "execution_scenarios": cfg["execution_scenarios"], "realistic_scenario": cfg.get("realistic_scenario"),
        "exits": cfg["exits"], "walk_forward": cfg["walk_forward"], "validation": cfg["validation"],
    }


@router.get("/regimes")
def get_regimes():
    """Market regimes with the share of each symbol's bars already stored locally."""
    cfg = _config()
    symbols = all_symbols(cfg)
    paper = cfg.get("paper_reference", {})
    out = []
    for name in cfg["regimes"]:
        regime = get_regime(cfg, name)
        cov = data_loader.coverage(symbols, regime["start"], regime["end"])
        out.append({
            "name": name, "label": regime["label"], "start": regime["start"].isoformat(),
            "end": regime["end"].isoformat(),
            "coverage": cov,
            "ready": all(c["coverage"] >= 0.99 for c in cov.values()),
            "symbols_ready": sum(c["coverage"] >= 0.99 for c in cov.values()),
            "symbols_total": len(cov),
            "paper_thresholds": (paper.get("thresholds") or {}).get(name),
            "paper_returns_pct": (paper.get("returns_pct") or {}).get(name),
        })
    return {"regimes": out, "symbols": symbols}


@router.get("/inventory")
def get_inventory():
    """What the local Parquet store holds, per symbol."""
    rows = data_loader.inventory()
    return {"symbols": rows, "count": len(rows), "store": str(data_loader.store_dir())}


@router.post("/download", status_code=202)
def start_download(req: DownloadRequest):
    """Fetch 1-minute klines from the Binance public data repository (background job)."""
    cfg = _config()
    spans = [_regime(cfg, n) for n in req.regimes] or [_span(cfg, None, req.start, req.end)]
    symbols = [base_asset(s) for s in (req.symbols or all_symbols(cfg))]

    def work(job: JobHandle) -> dict:
        summary = []
        starts: dict[str, Any] = {}
        if req.from_listing:
            job.progress(0.0, "finding listing dates", "")
            for sym in symbols:
                listed = data_loader.listing_date(sym)
                if listed is None:
                    job.log(f"{sym}: Binance does not list {sym}USDT")
                else:
                    starts[sym] = max(listed, spans[0]["start"])
                    job.log(f"{sym}: on Binance since {listed}; downloading from {starts[sym]}")
        for i, span in enumerate(spans):
            job.log(f"{span['name']}: {span['start']} to {span['end']} ({len(symbols)} symbols)")
            results = data_loader.download(
                symbols, span["start"], span["end"], force=req.force, log=job.log, starts=starts,
                progress=lambda done, total, sym, i=i: job.progress(
                    (i + done / total) / len(spans), "downloading", f"{span['name']}: {sym}"),
            )
            for item in results:
                if item["status"] != "ok":
                    job.log(f"{item['symbol']}: {item['status']} {item.get('error', '')}".strip())
            summary.append({"span": span["name"], "start": str(span["start"]), "end": str(span["end"]),
                            "symbols": results})
        problems = [s["symbol"] for block in summary for s in block["symbols"] if s["status"] != "ok"]
        job.log("download finished" + (f"; problems with {', '.join(sorted(set(problems)))}" if problems else ""))
        return {"spans": summary, "problems": sorted(set(problems))}

    title = "Download " + (", ".join(s["name"] for s in spans))
    return jobs.submit("download", title, work, pool="light")


@router.post("/import-csv")
def import_downloaded_csv():
    """Add the 1-minute CSV files saved by the Data Download tab to the research store."""
    imported, skipped = [], []
    for path in sorted(settings.DATA_DIR.glob("*_1m_*.csv")):
        try:
            imported.append({**data_loader.import_csv(path), "file": path.name})
        except Exception as exc:
            skipped.append({"file": path.name, "reason": str(exc)})
    return {"imported": imported, "skipped": skipped}


# --------------------------------------------------------------------------- analysis
@router.post("/analyze", status_code=202)
def start_analysis(req: AnalyzeRequest):
    """Cross-correlation, ISI, Granger causality and VAR impulse responses (background job)."""
    cfg = _config()
    span = _span(cfg, req.regime, req.start, req.end)
    symbols = [cfg["leader"]] + [base_asset(s) for s in (req.symbols or all_symbols(cfg)[1:])
                                 if base_asset(s) != cfg["leader"]]

    def work(job: JobHandle) -> dict:
        from crypto_compare.report import write_stats_files
        from crypto_compare.stats_analysis import analyze

        job.progress(0.05, "loading data", span["name"])
        panel = data_loader.load_panel(symbols, span["start"], span["end"])
        job.log(f"{panel.n_bars:,} bars for {', '.join(panel.symbols)}")
        job.progress(0.2, "computing statistics", "cross-correlation, Granger, VAR")
        stats = analyze(panel, cfg["leader"], symbols[1:], with_var=req.with_var, n_boot=req.n_boot,
                        seed=cfg["model"]["seed"])
        stats["regime"] = {"name": span["name"], "label": span["label"], "start": str(span["start"]),
                           "end": str(span["end"])}
        stats["quality"] = panel.quality
        write_stats_files(stats, reports_dir() / f"stats-{span['name']}")
        for finding in stats["findings"]:
            job.log(finding["description"])
        return to_jsonable(stats)

    return jobs.submit("analysis", f"Lag analysis: {span['name']}", work, pool="light", meta={"span": span["name"]})


@router.get("/stats")
def list_stats():
    """Names of the saved analyses."""
    root = reports_dir()
    names = sorted(p.parent.name[len("stats-"):] for p in root.glob("stats-*/stats.json")) if root.exists() else []
    return {"analyses": names}


@router.get("/stats/{name}")
def get_stats(name: str):
    """Result of the last analysis saved under this name (a regime name or ``start_end``)."""
    if not runs.valid_run_id(name):
        raise HTTPException(status_code=404, detail="analysis not found")
    path = reports_dir() / f"stats-{name}" / "stats.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="analysis not found; run it first")
    return read_json(path)


# --------------------------------------------------------------------------- backtests
def launch_backtest(req: BacktestRequest) -> dict:
    """Validate the request and queue the run. Shared with the legacy /api/training routes."""
    overrides: dict[str, Any] = dict(req.config or {})
    if req.selection:
        overrides = deep_merge(overrides, {"selection": {"mode": req.selection}})
    if req.feature_set:
        overrides = deep_merge(overrides, {"model": {"feature_set": req.feature_set}})
    if req.fee_rate is not None:
        overrides["fee_rate"] = req.fee_rate
    if req.controls is not None:
        overrides["controls"] = req.controls
    cfg = _config(overrides)
    if req.run_id and not runs.valid_run_id(req.run_id):
        raise HTTPException(status_code=400, detail="run_id may only contain letters, digits, '.', '_' and '-'")

    if req.mode == "walk_forward":
        span = _span(cfg, None, req.start, req.end)
        spans, title = [span], f"Walk-forward {span['start']} to {span['end']}"
    else:
        if not req.regimes:
            raise HTTPException(status_code=400, detail="select at least one regime")
        spans = [_regime(cfg, n) for n in req.regimes]
        title = "Backtest " + ", ".join(req.regimes)

    symbols = all_symbols(cfg)
    missing = []
    for span in spans:
        cov = data_loader.coverage(symbols, span["start"], span["end"])
        missing += [f"{sym} ({span['name']})" for sym, c in cov.items() if c["bars"] == 0]
    if missing:
        raise HTTPException(status_code=409, detail="no stored data for " + ", ".join(missing)
                            + ". Download it first.")

    def work(job: JobHandle) -> dict:
        from crypto_compare import backtest

        if req.mode == "walk_forward":
            results = backtest.run_walk_forward(cfg, spans[0]["start"], spans[0]["end"], run_id=req.run_id,
                                                log=job.log, progress=job.progress)
        else:
            results = backtest.run_experiment(cfg, req.regimes, run_id=req.run_id, log=job.log,
                                              progress=job.progress)
        return runs.summarize_run(results)

    return jobs.submit("backtest", title, work, pool="heavy",
                       meta={"mode": req.mode, "regimes": req.regimes, "symbols": symbols[1:]})


@router.post("/backtest", status_code=202)
def start_backtest(req: BacktestRequest):
    """Train, pick thresholds in-sample, evaluate out-of-sample, run controls, write the report."""
    return launch_backtest(req)


@router.get("/jobs")
def list_jobs(kind: str | None = Query(None, description="download, analysis or backtest")):
    items = jobs.list(kind)
    return {"jobs": items, "active": sum(j["status"] in ("queued", "running") for j in items)}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, logs_after: int = Query(0, ge=0, description="Skip this many log lines")):
    job = _job_or_404(job_id)
    job["log_count"] = len(job["logs"])
    job["logs"] = job["logs"][logs_after:]
    return job


# --------------------------------------------------------------------------- runs
@router.get("/runs")
def list_runs():
    items = runs.list_runs()
    return {"runs": items, "count": len(items)}


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    return read_json(_run_dir_or_404(run_id) / "results.json")


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
def get_run_report(run_id: str):
    path = _run_dir_or_404(run_id) / "report.html"
    if not path.exists():
        from crypto_compare.report import write_reports

        write_reports(read_json(path.parent / "results.json"), path.parent)
    return HTMLResponse(path.read_text(encoding="utf-8"))


@router.get("/runs/{run_id}/files/{filename}")
def get_run_file(run_id: str, filename: str):
    if filename not in runs.REPORT_FILES:
        raise HTTPException(status_code=404, detail="file not available")
    path = _run_dir_or_404(run_id) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="file not available")
    return FileResponse(path, filename=f"{run_id}-{filename}")


@router.delete("/runs/{run_id}")
def delete_run(run_id: str):
    if any(j["status"] in ("queued", "running") for j in jobs.list("backtest")):
        raise HTTPException(status_code=409, detail="a backtest is running; try again when it has finished")
    if not runs.delete_run(run_id):
        raise HTTPException(status_code=404, detail="run not found")
    return {"success": True, "message": f"Deleted run {run_id}"}


@router.get("/models")
def list_models():
    """Saved entry / hold classifiers with their out-of-sample scores."""
    items = runs.list_models()
    return {"models": items, "count": len(items)}


# --------------------------------------------------------------------------- live read-out
@router.get("/signals/live")
def live_signals(run_id: str | None = None, regime: str | None = None):
    """What the saved models say about the minute starting now (paper signals, no orders)."""
    from crypto_compare.live import live_signals as compute

    found = runs.latest_models_dir(run_id, regime)
    if found is None:
        raise HTTPException(status_code=404, detail="no trained models yet; run a backtest first")
    models_dir, used_run, used_regime = found
    try:
        out = compute(models_dir)
    except Exception as exc:
        logger.error(f"live signals failed: {exc}")
        raise HTTPException(status_code=502, detail=f"could not reach Binance: {exc}")
    out.update(run_id=used_run, regime=used_regime)
    return to_jsonable(out)
