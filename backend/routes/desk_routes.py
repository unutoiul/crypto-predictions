"""Trade-desk routes for the Live Dashboard: market backdrop, event risk and direction forecasts.

Training is a background job like the other long operations; poll ``/api/research/jobs/{id}``.
The read-outs are cached for a short while: hourly bars change once an hour, macro series
once a day.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from crypto_compare.config import load_config
from crypto_compare.desk import backdrop, bars, events, feeds, forecast, universe
from crypto_compare.jobs import JobHandle
from crypto_compare.utils import base_asset, to_jsonable
from routes.research_routes import jobs

router = APIRouter()
logger = logging.getLogger(__name__)

DAY_MS = 86_400_000
FORECAST_TTL, BACKDROP_TTL, EVENTS_TTL = 60, 900, 1800
_cache: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()
_bars_lock = threading.Lock()
_topped_up = {"at": 0.0}


def _cached(key: str, ttl: float, build: Callable[[], Any]) -> Any:
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = build()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def _settings() -> dict[str, Any]:
    return load_config()["desk"]


def _report_or_409() -> dict[str, Any]:
    report = forecast.load_report()
    if report is None:
        raise HTTPException(status_code=409, detail="the desk has no data yet; set it up first")
    return report


def _panel(report: dict[str, Any], *, since_ms: int | None = None, refresh: bool = True) -> bars.HourPanel:
    """The stored hourly bars of the desk's coins, topped up with the hours that closed since."""
    symbols = report["symbols"]
    with _bars_lock:   # one top-up at a time: two requests must not write the same files together
        if refresh and time.time() - _topped_up["at"] > FORECAST_TTL:
            try:
                bars.update(symbols, feeds.klines, start_ms=report["data"]["start_ms"], now_ms=int(time.time() * 1000))
            except feeds.FeedError as exc:
                raise HTTPException(status_code=502, detail=f"could not reach Binance: {exc}")
            _topped_up["at"] = time.time()
        return bars.load_panel(symbols, start_ms=since_ms)


# --------------------------------------------------------------------------- forecasts
@router.get("/forecast")
def get_forecast():
    """Direction forecasts for every followed coin, the test they passed or failed, and their record since."""
    report = forecast.load_report()
    if report is None:
        return {"status": "untrained", "settings": _settings()}

    def build() -> dict[str, Any]:
        earliest = min(report["live_from_ms"].values())
        panel = _panel(report, since_ms=earliest - 21 * DAY_MS)
        live = forecast.live(report, panel)
        return to_jsonable({"status": "ready", **{k: report[k] for k in (
            "created_at", "symbols", "horizons", "cost_bps", "data", "rules", "validation", "importance",
            "features")}, **live})

    return _cached("forecast", FORECAST_TTL, build)


@router.post("/train", status_code=202)
def start_training():
    """Download the hourly history of the most traded coins, test the forecasts walk-forward, save the models."""
    running = jobs.active("desk")
    if running:
        return running[0]
    settings = _settings()

    def work(job: JobHandle) -> dict:
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - int(settings["history_days"]) * DAY_MS
        job.progress(0.02, "choosing coins", "")
        if settings["universe"] == "auto":
            from routes.market_routes import _tokenised_assets

            symbols = universe.pick_symbols(feeds.tickers_24h(), int(settings["size"]), tokenised=_tokenised_assets())
        else:
            wanted = [base_asset(s) for s in settings["universe"]]
            symbols = list(forecast.LEADERS) + [s for s in wanted if s not in forecast.LEADERS]
        job.log(f"following {', '.join(symbols)}")
        rows = bars.update(symbols, feeds.klines, start_ms=start_ms, now_ms=now_ms,
                           progress=lambda done, total, sym: job.progress(0.02 + 0.18 * done / total, "downloading",
                                                                          f"hourly bars: {sym} ({done} of {total})"))
        needed = (int(settings["min_train_days"]) + int(settings["test_days"])) * 24
        keep = [s for s in symbols if (rows.get(s) or 0) >= needed]
        short = [s for s in symbols if s not in keep]
        if short:
            job.log(f"left out, too little history for the test: {', '.join(short)}")
        if not all(leader in keep for leader in forecast.LEADERS) or len(keep) < 5:
            raise RuntimeError("not enough coins with a long enough history to test the forecasts")
        panel = bars.load_panel(keep, start_ms=start_ms)
        job.log(f"{panel.n_hours:,} hours for {len(keep)} coins")
        report = forecast.train(panel, settings, log=job.log,
                                progress=lambda f, phase, detail: job.progress(0.2 + 0.8 * f, phase, detail))
        with _lock:
            _cache.clear()
        _topped_up["at"] = 0.0
        return to_jsonable({"symbols": report["symbols"], "horizons": report["horizons"],
                            "elapsed_seconds": report["elapsed_seconds"],
                            "edges": {h: sum(row["edge"] for row in v["buckets"]) for h, v in report["validation"].items()}})

    return jobs.submit("desk", "Trade desk: download, test and train", work, pool="heavy")


# --------------------------------------------------------------------------- backdrop
SOURCES: dict[str, Callable[[int], backdrop.Points]] = {
    "funding": lambda start: feeds.funding_history("BTCUSDT", start),
    "fear_greed": lambda start: feeds.fear_greed(0),
    "stablecoins": lambda start: feeds.stablecoin_supply(),
    "dollar": lambda start: feeds.yahoo_daily("DX-Y.NYB", "5y"),
    "stocks": lambda start: feeds.yahoo_daily("^GSPC", "5y"),
    "yields": lambda start: feeds.yahoo_daily("^TNX", "5y"),
    "vix": lambda start: feeds.yahoo_daily("^VIX", "5y"),
}
SOURCE_NAMES = {"funding": "Binance futures", "fear_greed": "alternative.me", "stablecoins": "DefiLlama",
                "dollar": "Yahoo Finance", "stocks": "Yahoo Finance", "yields": "Yahoo Finance", "vix": "Yahoo Finance"}


def _context_notes() -> list[tuple[str, str, str, str]]:
    """Readings without enough history to be scored: shown as context only."""
    notes = []
    try:
        interest = feeds.open_interest_history("BTCUSDT", 30)
        if len(interest) > 7 and interest[-8][1] > 0:
            change = interest[-1][1] / interest[-8][1] - 1.0
            notes.append(("open_interest", "Open interest (BTC perpetual)", f"{change:+.0%} in a week",
                          "Open interest rising faster than price means new leverage is carrying the move."))
    except feeds.FeedError:
        pass
    try:
        longs = feeds.long_short_ratio("BTCUSDT", 2)
        if longs:
            notes.append(("long_share", "Accounts net long (BTC perpetual)", f"{longs[-1][1]:.0%} of accounts",
                          "When most accounts sit on the same side, the squeeze comes from the other."))
    except feeds.FeedError:
        pass
    try:
        share = feeds.market_share()
        notes.append(("dominance", "Bitcoin's share of the market", f"{share['btc_dominance']:.0f}% of total value",
                      "A rising share means money is leaving alt-coins for Bitcoin."))
    except feeds.FeedError:
        pass
    return notes


@router.get("/backdrop")
def get_backdrop():
    """Market and macro conditions for alt-coins today, with what followed each kind of backdrop before."""
    report = _report_or_409()

    def build() -> dict[str, Any]:
        panel = _panel(report)
        start_ms = int(panel.ts[0])
        fetched: dict[str, backdrop.Points] = {}
        missing: list[str] = []

        def fetch(name: str) -> tuple[str, backdrop.Points | None]:
            try:
                return name, SOURCES[name](start_ms)
            except feeds.FeedError as exc:
                logger.warning(f"backdrop source {name} unavailable: {exc}")
                return name, None

        with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
            for name, points in pool.map(fetch, SOURCES):
                if points:
                    fetched[name] = points
                else:
                    missing.append(SOURCE_NAMES[name])
        daily = backdrop.assemble(panel, fetched, {"notes": _context_notes()})
        return to_jsonable({**backdrop.summary(daily), "unavailable": sorted(set(missing)),
                            "coins": len(panel.symbols) - len(forecast.LEADERS)})

    return _cached("backdrop", BACKDROP_TTL, build)


# --------------------------------------------------------------------------- events
@router.get("/events")
def get_events():
    """Scheduled events ahead and how far prices moved around the same kind of event before."""
    report = _report_or_409()

    def build() -> dict[str, Any]:
        panel = _panel(report, refresh=False)
        try:
            feed = feeds.calendar_week()
        except feeds.FeedError as exc:
            logger.warning(f"weekly calendar unavailable: {exc}")
            feed = None
        out = events.summary(panel, events.load_calendar(), int(time.time() * 1000), feed)
        return to_jsonable({**out, "feed_available": feed is not None})

    return _cached("events", EVENTS_TTL, build)
