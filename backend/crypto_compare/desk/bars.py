"""Hourly bars: a small Parquet store topped up from Binance, and the aligned panel built from it.

Only bars that have closed are stored, so nothing downstream can see a price that is still moving.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
import polars as pl

from ..utils import data_dir, pair_symbol

HOUR_MS = 3_600_000
FIELDS = ("open", "high", "low", "close", "quote_volume", "taker_quote")

# fetch(pair, interval, start_ms, end_ms) -> raw klines, or None for a pair the exchange does not know
Fetch = Callable[[str, str, int, int], list[list[Any]] | None]


def bars_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "desk" / "klines_1h"


def frame_from_klines(raw: list[list[Any]]) -> pl.DataFrame:
    """Binance kline rows -> the stored columns (``taker_quote`` is the part of the volume bought at the ask)."""
    return pl.DataFrame({
        "ts": [int(k[0]) for k in raw],
        "open": [float(k[1]) for k in raw], "high": [float(k[2]) for k in raw],
        "low": [float(k[3]) for k in raw], "close": [float(k[4]) for k in raw],
        "quote_volume": [float(k[7]) for k in raw], "taker_quote": [float(k[10]) for k in raw],
    }, schema={"ts": pl.Int64, **{name: pl.Float64 for name in FIELDS}})


def read_symbol(symbol: str, root: Path | None = None) -> pl.DataFrame | None:
    path = bars_dir(root) / f"{symbol}.parquet"
    return pl.read_parquet(path) if path.exists() else None


def update_symbol(symbol: str, fetch: Fetch, *, start_ms: int, now_ms: int, root: Path | None = None,
                  quote: str = "USDT") -> int | None:
    """Add the hours that closed since the last update. Returns the stored row count, ``None`` for an unknown pair."""
    existing = read_symbol(symbol, root)
    path = bars_dir(root) / f"{symbol}.parquet"
    since_path = path.with_suffix(".since")   # how far back this symbol has already been asked for
    closed_before = (int(now_ms) // HOUR_MS) * HOUR_MS  # a bar opening here is still in progress
    start = int(start_ms) // HOUR_MS * HOUR_MS
    spans = []
    if existing is None or not existing.height:
        spans.append((start, closed_before))
    else:
        asked_since = int(since_path.read_text()) if since_path.exists() else int(existing["ts"].min())
        if start < asked_since:   # a longer history is wanted than was stored
            spans.append((start, int(existing["ts"].min())))
        spans.append((int(existing["ts"].max()) + HOUR_MS, closed_before))
    frames = [] if existing is None else [existing]
    fetched = False
    for lo, hi in spans:
        if lo >= hi:
            continue
        raw = fetch(pair_symbol(symbol, quote), "1h", lo, hi)
        if raw is None:
            return None
        frames.append(frame_from_klines([k for k in raw if int(k[0]) < closed_before]))
        fetched = True
    merged = pl.concat(frames).unique(subset="ts", keep="last").sort("ts") if frames else frame_from_klines([])
    path.parent.mkdir(parents=True, exist_ok=True)
    if fetched:   # written beside the file and swapped in, so a reader never meets a half-written store
        scratch = path.with_suffix(".writing")
        merged.write_parquet(scratch)
        scratch.replace(path)
    if not since_path.exists() or start < int(since_path.read_text()):
        since_path.write_text(str(start))
    return merged.height


def update(symbols: list[str], fetch: Fetch, *, start_ms: int, now_ms: int, root: Path | None = None,
           workers: int = 6, progress: Callable[[int, int, str], None] | None = None) -> dict[str, int | None]:
    """Top up every symbol; the result maps each to its row count (``None``: not on the exchange)."""
    out: dict[str, int | None] = {}

    def one(symbol: str) -> int | None:
        return update_symbol(symbol, fetch, start_ms=start_ms, now_ms=now_ms, root=root)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(symbols)))) as pool:
        for done, (symbol, rows) in enumerate(zip(symbols, pool.map(one, symbols)), start=1):
            out[symbol] = rows
            if progress:
                progress(done, len(symbols), symbol)
    return out


@dataclass
class HourPanel:
    """Every symbol on one hourly clock. Arrays are ``[hours, symbols]``; a missing bar is NaN."""

    ts: np.ndarray            # open time of each hour, epoch ms, no gaps
    symbols: list[str]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    quote_volume: np.ndarray
    taker_quote: np.ndarray

    @property
    def n_hours(self) -> int:
        return int(len(self.ts))

    def tail(self, hours: int) -> "HourPanel":
        cut = slice(max(0, self.n_hours - int(hours)), None)
        return HourPanel(self.ts[cut], self.symbols, *(getattr(self, name)[cut] for name in FIELDS))


def panel_from_frames(frames: dict[str, pl.DataFrame], start_ms: int | None = None) -> HourPanel:
    """Align frames on a gap-free hourly clock from the earliest to the latest stored bar."""
    symbols = [s for s, df in frames.items() if df is not None and df.height]
    if not symbols:
        raise ValueError("no hourly bars are stored yet")
    first = min(int(frames[s]["ts"].min()) for s in symbols)
    last = max(int(frames[s]["ts"].max()) for s in symbols)
    if start_ms is not None:
        first = max(first, int(start_ms) // HOUR_MS * HOUR_MS)
    ts = np.arange(first, last + HOUR_MS, HOUR_MS, dtype=np.int64)
    arrays = {name: np.full((len(ts), len(symbols)), np.nan) for name in FIELDS}
    for j, symbol in enumerate(symbols):
        df = frames[symbol].filter(pl.col("ts") >= first)
        rows = ((df["ts"].to_numpy() - first) // HOUR_MS).astype(np.int64)
        for name in FIELDS:
            arrays[name][rows, j] = df[name].to_numpy()
    return HourPanel(ts, symbols, **arrays)


def load_panel(symbols: list[str], *, root: Path | None = None, start_ms: int | None = None) -> HourPanel:
    return panel_from_frames({s: read_symbol(s, root) for s in symbols}, start_ms)
