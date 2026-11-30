"""Pipeline routes: study -> training -> strategy -> live signals, each step reading the one before.

The three long steps are background jobs like the other long operations; poll
``/api/jobs/{id}``. They share the heavy queue, so they run one at a time.
"""
from __future__ import annotations

import gc
import logging
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from crypto_compare import data_loader
from crypto_compare.config import load_config
from crypto_compare.desk import feeds
from crypto_compare.jobs import JobHandle
from crypto_compare.pipeline import analysis, builder, live, preview, store, training
from crypto_compare.pipeline.bars import TIMEFRAMES, Bars, base_of, step_ms
from crypto_compare.pipeline.events import HORIZONS, REF_HORIZON, entry_delay_seconds, feature_labels, pattern_labels
from crypto_compare.pipeline.stats import rules
from crypto_compare.utils import base_asset, parse_date, to_jsonable
from routes.jobs_routes import jobs

router = APIRouter()
logger = logging.getLogger(__name__)

NAMES = {"analysis": "study", "training": "training", "strategy": "strategy"}
JOB_KINDS = {"analysis": "study", "training": "patterns", "strategy": "strategy"}
BAR_GRACE_MS = 4_000     # the exchange needs a moment to publish a bar after it closes
_bars: dict[tuple[str, tuple[str, ...]], tuple[int, Bars]] = {}
_bars_lock = threading.Lock()


class StudyRequest(BaseModel):
    coins: list[str] = Field(..., description="Base assets to study, without the leader")
    start: str = Field(..., description="First day, YYYY-MM-DD (UTC)")
    end: str = Field(..., description="Last day, YYYY-MM-DD (UTC)")
    timeframes: list[str] | None = None
    threshold: float | None = Field(None, description="Impact threshold in typical Bitcoin bar moves")
    delay_seconds: int | None = Field(None, ge=0, le=240, description="Entry this many seconds after the bar closes")


class TrainingRequest(BaseModel):
    analysis_id: str
    cost_bps: float | None = Field(None, ge=0, le=200, description="Round-trip cost in basis points")


class PatternChoice(BaseModel):
    timeframe: str
    pattern: str


class StrategyRequest(BaseModel):
    training_id: str
    patterns: list[PatternChoice]
    name: str | None = None
    cost_bps: float | None = Field(None, ge=0, le=200)


def _defaults() -> dict[str, Any]:
    return load_config()["pipeline"]


def _document(kind: str, item_id: str) -> dict[str, Any]:
    document = store.load(kind, item_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"{NAMES[kind]} not found")
    return document


def _done(document: dict[str, Any]) -> dict[str, Any]:
    """What a finished job reports. The bars of a run are large: hand their memory back before the next request."""
    gc.collect()
    return {"id": document["id"], **document["summary"]}


def _busy(kind: str) -> None:
    if jobs.active(JOB_KINDS[kind]):
        raise HTTPException(status_code=409, detail=f"a {NAMES[kind]} is already running; wait for it to finish")


def _delete(kind: str, item_id: str) -> dict[str, Any]:
    _document(kind, item_id)
    used_by = store.children(kind, item_id)
    if used_by:
        raise HTTPException(status_code=409, detail=f"this {NAMES[kind]} is used by {', '.join(used_by)}; delete those first")
    if any(jobs.active(k) for k in JOB_KINDS.values()):
        raise HTTPException(status_code=409, detail="a pipeline job is running; try again when it has finished")
    store.delete(kind, item_id)
    return {"success": True, "message": f"Deleted {NAMES[kind]} {item_id}"}


# --------------------------------------------------------------------------- options and data
@router.get("/options")
def get_options():
    """Defaults of the pipeline, the patterns it knows, and the coins whose one-minute bars are stored."""
    defaults = _defaults()
    return {
        "defaults": {**{key: defaults[key] for key in ("leader", "coins", "history_days", "threshold", "cost_bps",
                                                       "min_train_days", "test_days", "ladder")},
                     "timeframes": [tf for tf in defaults["timeframes"] if tf in TIMEFRAMES],
                     "delay_seconds": entry_delay_seconds(defaults)},
        "timeframes": list(TIMEFRAMES), "horizons": list(HORIZONS), "ref_horizon": REF_HORIZON,
        "limits": {"one_second_days": analysis.ONE_SECOND_MAX_DAYS, "one_minute_days": analysis.ONE_MINUTE_MAX_DAYS},
        "patterns": pattern_labels(), "features": feature_labels(), "rules": rules(),
        # what is stored, by bar length: one-minute bars for 1m to 15m, one-second bars for studies with 1s
        "stored": data_loader.stored_list(interval="1m"), "stored_seconds": data_loader.stored_list(interval="1s"),
    }


class DeleteStoredRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=1, max_length=500)
    interval: str = Field("1m", pattern="^(1m|1s)$", description="Which bars to remove: one-minute or one-second")


@router.post("/stored/delete")
def delete_stored(req: DeleteStoredRequest):
    """Remove the stored one-minute bars of the given coins. Saved studies, trainings and strategies stay."""
    if jobs.active("download") or any(jobs.active(kind) for kind in JOB_KINDS.values()):
        raise HTTPException(status_code=409, detail="a download, study, training or backtest is running; "
                                                    "delete when it has finished")
    try:
        removed = [data_loader.delete_symbol(symbol, interval=req.interval) for symbol in dict.fromkeys(req.symbols)]
    except data_loader.DataError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    gone = [item for item in removed if item["months"]]
    logger.info(f"deleted stored bars of {', '.join(item['symbol'] for item in gone) or 'nothing'}")
    return {"removed": removed, "freed_mb": round(sum(item["bytes"] for item in removed) / 1e6, 1)}


@router.get("/listings")
def get_listings(coins: str = Query(..., description="Comma-separated base assets")):
    """The first day each coin traded against USDT on Binance (``null``: not listed)."""
    from concurrent.futures import ThreadPoolExecutor

    symbols = list(dict.fromkeys(base_asset(s) for s in coins.split(",") if s.strip()))[:60]
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            days = list(pool.map(data_loader.listing_date, symbols))
        return {"listings": {sym: (None if day is None else day.isoformat()) for sym, day in zip(symbols, days)}}
    except data_loader.DataError as exc:
        raise HTTPException(status_code=502, detail=f"could not reach Binance: {exc}")


@router.get("/coverage")
def get_coverage(coins: str = Query(..., description="Comma-separated base assets"), start: str = Query(...),
                 end: str = Query(...), interval: str = Query("1m", pattern="^(1m|1s)$")):
    """Share of the one-minute (or one-second) bars of each coin that is stored for the period."""
    symbols = [base_asset(s) for s in coins.split(",") if s.strip()]
    try:
        first, last = parse_date(start), parse_date(end)
    except ValueError:
        raise HTTPException(status_code=400, detail="dates must be YYYY-MM-DD")
    if last < first or not symbols:
        raise HTTPException(status_code=400, detail="give coins and a period that ends after it starts")
    found = data_loader.coverage(symbols, first, last, interval=interval)
    return {"coverage": found, "ready": all(c["coverage"] >= 0.98 for c in found.values()),
            "missing": [s for s, c in found.items() if c["coverage"] < 0.98]}


@router.get("/impacts")
def get_impacts(coins: str = Query(..., description="Comma-separated base assets, without the leader"),
                start: str = Query(...), end: str = Query(...),
                timeframes: str | None = Query(None, description="Comma-separated; the usual ones when left out")):
    """What every impact threshold would give for this choice, before a study is run.

    Per timeframe: the impacts on the leader's stored bars, the cases training would score on
    its test months and the days they fall on. Only the leader's bars are read.
    """
    defaults = _defaults()
    raw: dict[str, Any] = {"coins": [s for s in coins.split(",") if s.strip()], "start": start, "end": end}
    if timeframes:
        raw["timeframes"] = [tf.strip() for tf in timeframes.split(",")]
    try:
        return preview.impacts(analysis.clean_settings(raw, defaults), defaults)
    except data_loader.DataError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --------------------------------------------------------------------------- step 1: the study
@router.post("/analyses", status_code=202)
def start_study(req: StudyRequest):
    """Study how the chosen coins respond to Bitcoin impacts on each timeframe (background job)."""
    _busy("analysis")
    defaults = _defaults()
    try:
        settings = analysis.clean_settings(req.model_dump(exclude_none=True), defaults)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    base = base_of(settings["timeframes"])
    found = data_loader.coverage([settings["leader"]] + settings["coins"], settings["start"], settings["end"], interval=base)
    missing = [sym for sym, c in found.items() if c["bars"] == 0]
    if missing:
        raise HTTPException(status_code=409, detail=f"no stored {'one-second' if base == '1s' else 'one-minute'} bars for " + ", ".join(missing)
                            + " in this period. Download them first.")

    def work(job: JobHandle) -> dict:
        document = analysis.run(settings, defaults, log=job.log, progress=job.progress)
        return _done(document)

    return jobs.submit(JOB_KINDS["analysis"], f"Study: {len(settings['coins'])} coins, {settings['start']} to {settings['end']}",
                       work, pool="heavy", meta={"coins": settings["coins"]})


@router.get("/analyses")
def list_studies():
    return {"analyses": store.listing("analysis")}


@router.get("/analyses/{item_id}")
def get_study(item_id: str):
    return _document("analysis", item_id)


@router.delete("/analyses/{item_id}")
def delete_study(item_id: str):
    return _delete("analysis", item_id)


# --------------------------------------------------------------------------- step 2: training
@router.post("/trainings", status_code=202)
def start_training(req: TrainingRequest):
    """Rank the patterns of a saved study walk-forward and train the model behind the percentages."""
    _busy("training")
    study = _document("analysis", req.analysis_id)
    defaults = _defaults()
    overrides = {} if req.cost_bps is None else {"cost_bps": req.cost_bps}

    def work(job: JobHandle) -> dict:
        document = training.run(req.analysis_id, overrides, defaults, log=job.log, progress=job.progress)
        return _done(document)

    return jobs.submit(JOB_KINDS["training"], f"Training on study {req.analysis_id}", work, pool="heavy",
                       meta={"analysis_id": req.analysis_id, "coins": study["settings"]["coins"]})


@router.get("/trainings")
def list_trainings():
    return {"trainings": store.listing("training")}


@router.get("/trainings/{item_id}")
def get_training(item_id: str):
    return _document("training", item_id)


@router.delete("/trainings/{item_id}")
def delete_training(item_id: str):
    return _delete("training", item_id)


# --------------------------------------------------------------------------- step 3: strategies
@router.post("/strategies", status_code=202)
def start_strategy(req: StrategyRequest):
    """Search a stop and three targets for the chosen patterns and test the result walk-forward."""
    _busy("strategy")
    trained = _document("training", req.training_id)
    if not req.patterns:
        raise HTTPException(status_code=400, detail="choose at least one pattern")
    known = pattern_labels()
    for choice in req.patterns:
        if choice.timeframe not in trained["timeframes"] or choice.pattern not in known:
            raise HTTPException(status_code=400, detail=f"unknown pattern: {choice.timeframe} {choice.pattern}")
    defaults = _defaults()
    raw = {"patterns": [c.model_dump() for c in req.patterns], "name": req.name}
    if req.cost_bps is not None:
        raw["cost_bps"] = req.cost_bps

    def work(job: JobHandle) -> dict:
        document = builder.run(req.training_id, raw, defaults, log=job.log, progress=job.progress)
        return _done(document)

    return jobs.submit(JOB_KINDS["strategy"], f"Strategy from training {req.training_id}", work, pool="heavy",
                       meta={"training_id": req.training_id, "patterns": len(req.patterns)})


@router.get("/strategies")
def list_strategies():
    return {"strategies": store.listing("strategy")}


@router.get("/strategies/{item_id}")
def get_strategy(item_id: str):
    return _document("strategy", item_id)


@router.delete("/strategies/{item_id}")
def delete_strategy(item_id: str):
    return _delete("strategy", item_id)


# --------------------------------------------------------------------------- step 4: live
def _live_bars(symbols: list[str], timeframe: str, now_ms: int) -> Bars:
    """Bars of one timeframe, fetched once per bar: nothing changes until the next bar closes."""
    key = (timeframe, tuple(symbols))
    with _bars_lock:
        hit = _bars.get(key)
        if hit and now_ms < hit[0]:
            return hit[1]
        bars = live.fetch_bars(symbols, timeframe, feeds.recent_klines, now_ms)
        step = step_ms(timeframe)
        _bars[key] = (int(bars.ts[-1]) + 2 * step + BAR_GRACE_MS, bars)
        return bars


@router.get("/live")
def get_live(strategy_id: str = Query(...), timeframes: str | None = Query(None, description="Comma-separated; default all")):
    """What a saved strategy says about the bars that have just closed (signals only, no orders)."""
    strategy = _document("strategy", strategy_id)
    trained = store.load("training", strategy["training_id"])
    if trained is None:
        raise HTTPException(status_code=409, detail="the training this strategy was built from has been deleted")
    wanted = [tf.strip() for tf in timeframes.split(",") if tf.strip()] if timeframes else None
    if wanted and any(tf not in TIMEFRAMES for tf in wanted):
        raise HTTPException(status_code=400, detail="unknown timeframe; choose from " + ", ".join(TIMEFRAMES))
    now_ms = int(time.time() * 1000)
    symbols = [strategy["settings"]["leader"]] + strategy["settings"]["coins"]
    try:
        out = live.read(strategy, trained, feeds.recent_klines, now_ms, timeframes=wanted,
                        bars_of=lambda tf: _live_bars(symbols, tf, now_ms))
    except Exception as exc:
        logger.error(f"pipeline live read-out failed: {exc}")
        raise HTTPException(status_code=502, detail=f"could not read the market: {exc}")
    out["strategy"] = {"id": strategy["id"], "name": strategy.get("name"), "training_id": strategy["training_id"],
                       "analysis_id": strategy.get("analysis_id"), "created_at": strategy["created_at"],
                       "cost_bps": strategy["settings"]["cost_bps"]}
    return to_jsonable(out)
