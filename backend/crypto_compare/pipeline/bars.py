"""Bars of the pipeline: stored one-second or one-minute bars and the timeframes built from them.

The timeframes run from one second to fifteen minutes: a coin follows Bitcoin within seconds
to minutes, so nothing longer is studied. A run that includes one-second bars is built from
the one-second store, every other run from the one-minute store; that stored bar length is
the *base* of the run. The base bars stay in memory as the path between two bars of a longer
timeframe: a stop or a target is resolved on them, so the order in which prices were touched
is known to the second (or the minute) instead of being guessed from one candle.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .. import data_loader
from ..utils import MS_PER_MINUTE, base_asset, date_to_ms, ms_to_iso

TIMEFRAMES: dict[str, int] = {"1s": 1, "1m": 60, "5m": 300, "10m": 600, "15m": 900}    # bar length in seconds
BASES: dict[str, int] = {"1s": 1_000, "1m": 60_000}       # the stored bar lengths a run can be built from, in ms
# what the exchange serves live: it has no 10-minute klines, so those are built from 5-minute ones
LIVE_SOURCE: dict[str, tuple[str, int]] = {"1s": ("1s", 1), "1m": ("1m", 1), "5m": ("5m", 1), "10m": ("5m", 2), "15m": ("15m", 1)}
FIELDS = ("open", "high", "low", "close", "quote_volume")


def step_ms(timeframe: str) -> int:
    """Length of one bar of ``timeframe`` in milliseconds."""
    return TIMEFRAMES[timeframe] * 1000


def base_of(timeframes: list[str]) -> str:
    """The stored bar length a run with these timeframes is built from."""
    return "1s" if "1s" in timeframes else "1m"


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
    def step_ms(self) -> int:
        return step_ms(self.timeframe)

    @property
    def n_bars(self) -> int:
        return int(len(self.ts))

    def index(self, symbol: str) -> int:
        return self.symbols.index(base_asset(symbol))


@dataclass
class Minutes:
    """Highs, lows and closes of the base bars on a gap-free clock starting at ``start_ms``.

    The name is from when the base was always a minute: ``step_ms`` says how long one step of
    the path is, 60,000 for one-minute bars and 1,000 for one-second bars.
    """

    start_ms: int
    symbols: list[str]
    high: np.ndarray          # float32 [steps, symbols]
    low: np.ndarray
    close: np.ndarray
    step_ms: int = MS_PER_MINUTE

    def steps(self, timeframe: str) -> int:
        """How many steps of the path make one bar of ``timeframe``."""
        return step_ms(timeframe) // self.step_ms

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
        return self.minutes.start_ms + self.minutes.n * self.minutes.step_ms

    @property
    def base(self) -> str:
        return next(name for name, ms in BASES.items() if ms == self.minutes.step_ms)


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
                store: Path | None = None, base: str | None = None) -> Market:
    """Stored bars of ``symbols`` over [start, end], and the timeframes built from them.

    ``base`` is the stored bar length to build from: by default one-second bars when "1s" is
    among the timeframes and one-minute bars otherwise. The clock runs from ``start`` 00:00 UTC
    to the last whole hour that is stored. A step a coin did not print keeps its previous close
    with no volume. On a one-second base everything is kept in 32 bits and the one-second
    timeframe shares the arrays of the path: a month of seconds is 2.6 million rows a coin.
    """
    symbols = list(dict.fromkeys(base_asset(s) for s in symbols))
    timeframes = [tf for tf in TIMEFRAMES if tf != "1s"] if timeframes is None else list(timeframes)
    unknown = [tf for tf in timeframes if tf not in TIMEFRAMES]
    if unknown:
        raise ValueError(f"unknown timeframe: {', '.join(unknown)}")
    base = base or base_of(timeframes)
    if base not in BASES or ("1s" in timeframes and base != "1s"):
        raise ValueError(f"the timeframes {', '.join(timeframes)} cannot be built from {base} bars")
    unit = BASES[base]
    word = "one-second" if base == "1s" else "one-minute"
    start_ms = date_to_ms(start)
    stored = data_loader.span(symbols, start, end, store=store, interval=base)
    missing = [sym for sym in symbols if stored[sym] is None]
    if missing:
        raise data_loader.DataError(f"no stored {word} data for {', '.join(missing)}; download it first")
    last_ms = max(last for _, last in stored.values())
    hour = 3_600_000 // unit
    n = int((last_ms - start_ms) // unit + 1)
    n -= n % hour   # whole hours only: every timeframe then ends on a bar that has closed
    if n < hour:
        raise data_loader.DataError("less than an hour of data in the chosen period")

    wide = np.float32 if base == "1s" else np.float64
    steps = {tf: step_ms(tf) // unit for tf in timeframes}
    bar_fields = {tf: {name: np.full((n // steps[tf], len(symbols)), np.nan, dtype=wide) for name in FIELDS}
                  for tf in timeframes}
    if "1s" in timeframes:      # the one-second bars are the path itself: one copy of both
        minute_fields = {name: bar_fields["1s"][name] for name in ("high", "low", "close")}
    else:
        minute_fields = {name: np.full((n, len(symbols)), np.nan, dtype=np.float32) for name in ("high", "low", "close")}
    quality: dict[str, Any] = {}
    for j, sym in enumerate(symbols):   # one coin at a time: a year of minutes for a dozen coins is large
        stored_bars = data_loader.read_columns(sym, start, end, FIELDS, store=store, interval=base)
        pos = ((stored_bars["open_time"] - start_ms) // unit).astype(np.int64)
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
            for name, values in (column if steps[tf] == 1 else _aggregate(column, steps[tf])).items():
                bar_fields[tf][name][:, j] = values
        quality[sym] = {"minutes": int(len(pos)), "coverage": round(len(pos) / n, 4), "filled": int(gap.sum()),
                        "first": ms_to_iso(start_ms + int(pos[0]) * unit) if len(pos) else None,
                        "last": ms_to_iso(start_ms + int(pos[-1]) * unit) if len(pos) else None}
        del column, stored_bars

    bars = {tf: Bars(tf, start_ms + np.arange(n // steps[tf], dtype=np.int64) * step_ms(tf), symbols, **bar_fields[tf])
            for tf in timeframes}
    return Market(symbols, Minutes(start_ms, symbols, **minute_fields, step_ms=unit), bars, quality)


def bars_from_klines(raw: dict[str, list[list[Any]] | None], timeframe: str, now_ms: int) -> Bars:
    """Exchange klines of one timeframe -> bars on one clock. Only bars that have closed are kept.

    The first symbol sets the clock. A symbol the exchange does not know is left as NaN; a bar a
    coin did not print keeps its previous close.
    """
    step = step_ms(timeframe)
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
