"""Bars of the pipeline: one-minute bars from the research store and the timeframes built from them.

The one-minute bars stay in memory as the path between two bars of a longer timeframe: a
stop or a target is resolved on them, so the order in which prices were touched is known to
the minute instead of being guessed from one candle.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .. import data_loader
from ..utils import MS_PER_MINUTE, base_asset, date_to_ms, ms_to_iso

TIMEFRAMES: dict[str, int] = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
FIELDS = ("open", "high", "low", "close", "quote_volume")


@dataclass
class Bars:
    """Every symbol on one clock at one timeframe. Arrays are ``[bars, symbols]``; NaN before a coin traded."""

    timeframe: str
    ts: np.ndarray            # open time of each bar, epoch ms, no gaps
    symbols: list[str]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    quote_volume: np.ndarray

    @property
    def minutes(self) -> int:
        return TIMEFRAMES[self.timeframe]

    @property
    def n_bars(self) -> int:
        return int(len(self.ts))

    def index(self, symbol: str) -> int:
        return self.symbols.index(base_asset(symbol))


@dataclass
class Minutes:
    """One-minute highs, lows and closes on a gap-free clock starting at ``start_ms``."""

    start_ms: int
    symbols: list[str]
    high: np.ndarray          # float32 [minutes, symbols]
    low: np.ndarray
    close: np.ndarray

    @property
    def n(self) -> int:
        return int(self.close.shape[0])


@dataclass
class Market:
    """What one run of the pipeline works on: the minute path and the bars of each timeframe."""

    symbols: list[str]
    minutes: Minutes
    bars: dict[str, Bars]
    quality: dict[str, Any]

    @property
    def start_ms(self) -> int:
        return self.minutes.start_ms

    @property
    def end_ms(self) -> int:
        return self.minutes.start_ms + self.minutes.n * MS_PER_MINUTE


def _forward_fill(values: np.ndarray) -> np.ndarray:
    """NaNs take the last finite value before them; leading NaNs stay."""
    known = np.isfinite(values)
    last = np.where(known, np.arange(len(values)), 0)
    np.maximum.accumulate(last, out=last)
    out = values[last]
    out[~np.maximum.accumulate(known)] = np.nan
    return out


def _aggregate(minute: dict[str, np.ndarray], step: int) -> dict[str, np.ndarray]:
    """One symbol's minute columns -> bars of ``step`` minutes. A bar with a missing minute is NaN."""
    shaped = {name: values.reshape(-1, step) for name, values in minute.items()}
    whole = np.isfinite(shaped["close"]).all(axis=1)
    out = {
        "open": shaped["open"][:, 0].copy(),
        "high": np.fmax.reduce(shaped["high"], axis=1),
        "low": np.fmin.reduce(shaped["low"], axis=1),
        "close": shaped["close"][:, -1].copy(),
        "quote_volume": shaped["quote_volume"].sum(axis=1),
    }
    for values in out.values():
        values[~whole] = np.nan
    return out


def load_market(symbols: list[str], start: Any, end: Any, timeframes: list[str] | None = None, *,
                store: Path | None = None) -> Market:
    """One-minute bars of ``symbols`` over [start, end] from the research store, and their timeframes.

    The clock runs from ``start`` 00:00 UTC to the last whole hour that is stored. A minute a
    coin did not print keeps its previous close with no volume, as in the research panels.
    """
    symbols = list(dict.fromkeys(base_asset(s) for s in symbols))
    timeframes = list(timeframes or TIMEFRAMES)
    unknown = [tf for tf in timeframes if tf not in TIMEFRAMES]
    if unknown:
        raise ValueError(f"unknown timeframe: {', '.join(unknown)}")
    start_ms = date_to_ms(start)
    stored = data_loader.span(symbols, start, end, store=store)
    missing = [sym for sym in symbols if stored[sym] is None]
    if missing:
        raise data_loader.DataError(f"no stored one-minute data for {', '.join(missing)}; download it first")
    last_ms = max(last for _, last in stored.values())
    n = int((last_ms - start_ms) // MS_PER_MINUTE + 1)
    n -= n % 60   # whole hours only: every timeframe then ends on a bar that has closed
    if n < 60:
        raise data_loader.DataError("less than an hour of data in the chosen period")

    minute_fields = {name: np.full((n, len(symbols)), np.nan, dtype=np.float32) for name in ("high", "low", "close")}
    bar_fields = {tf: {name: np.full((n // TIMEFRAMES[tf], len(symbols)), np.nan) for name in FIELDS}
                  for tf in timeframes}
    quality: dict[str, Any] = {}
    for j, sym in enumerate(symbols):   # one coin at a time: a year of minutes for a dozen coins is large
        stored_bars = data_loader.read_columns(sym, start, end, FIELDS, store=store)
        pos = ((stored_bars["open_time"] - start_ms) // MS_PER_MINUTE).astype(np.int64)
        keep = (pos >= 0) & (pos < n)
        pos = pos[keep]
        column = {name: np.full(n, np.nan) for name in FIELDS}
        for name in FIELDS:
            column[name][pos] = stored_bars[name][keep]
        close = _forward_fill(column["close"])
        gap = ~np.isfinite(column["close"]) & np.isfinite(close)
        for name in ("open", "high", "low"):
            column[name][gap] = close[gap]
        column["quote_volume"][gap] = 0.0
        column["close"] = close
        for name in minute_fields:
            minute_fields[name][:, j] = column[name]
        for tf in timeframes:
            for name, values in _aggregate(column, TIMEFRAMES[tf]).items():
                bar_fields[tf][name][:, j] = values
        quality[sym] = {"minutes": int(len(pos)), "coverage": round(len(pos) / n, 4), "filled": int(gap.sum()),
                        "first": ms_to_iso(start_ms + int(pos[0]) * MS_PER_MINUTE) if len(pos) else None,
                        "last": ms_to_iso(start_ms + int(pos[-1]) * MS_PER_MINUTE) if len(pos) else None}
        del column, stored_bars

    bars = {tf: Bars(tf, start_ms + np.arange(n // TIMEFRAMES[tf], dtype=np.int64) * TIMEFRAMES[tf] * MS_PER_MINUTE,
                     symbols, **bar_fields[tf]) for tf in timeframes}
    return Market(symbols, Minutes(start_ms, symbols, **minute_fields), bars, quality)


def bars_from_klines(raw: dict[str, list[list[Any]] | None], timeframe: str, now_ms: int) -> Bars:
    """Exchange klines of one timeframe -> bars on one clock. Only bars that have closed are kept.

    The first symbol sets the clock. A symbol the exchange does not know is left as NaN; a bar a
    coin did not print keeps its previous close.
    """
    step = TIMEFRAMES[timeframe] * MS_PER_MINUTE
    symbols = list(raw)
    closed = {sym: [k for k in (rows or []) if int(k[0]) + step <= now_ms] for sym, rows in raw.items()}
    lead = closed[symbols[0]]
    if not lead:
        raise ValueError(f"no closed {timeframe} bars for {symbols[0]}")
    first, last = int(lead[0][0]), int(lead[-1][0])
    n = (last - first) // step + 1
    fields = {name: np.full((n, len(symbols)), np.nan) for name in FIELDS}
    for j, sym in enumerate(symbols):
        rows = [k for k in closed[sym] if first <= int(k[0]) <= last]
        if not rows:
            continue
        pos = np.array([(int(k[0]) - first) // step for k in rows], dtype=np.int64)
        column = {name: np.full(n, np.nan) for name in FIELDS}
        for name, at in (("open", 1), ("high", 2), ("low", 3), ("close", 4), ("quote_volume", 7)):
            column[name][pos] = [float(k[at]) for k in rows]
        close = _forward_fill(column["close"])
        gap = ~np.isfinite(column["close"]) & np.isfinite(close)
        for name in ("open", "high", "low"):
            column[name][gap] = close[gap]
        column["quote_volume"][gap] = 0.0
        column["close"] = close
        for name in FIELDS:
            fields[name][:, j] = column[name]
    return Bars(timeframe, first + np.arange(n, dtype=np.int64) * step, symbols, **fields)
