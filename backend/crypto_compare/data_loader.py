"""Binance spot 1-minute klines: download, Parquet storage, aligned loading.

Source of truth is the Binance Public Data repository (https://data.binance.vision),
which publishes one zip per symbol per month (and per day for the current month).
Files dated 2025-01-01 or later carry timestamps in *microseconds*; older files use
milliseconds. Everything is normalised to epoch milliseconds (UTC) on ingestion.

Storage layout::

    data/binance_spot_1m/
        QKCUSDT/
            QKCUSDT-1m-2024-03.parquet
            manifest.json          # source URL, sha256, row count, download time per month

The manifest is the provenance record: raw data is not version-controlled, so each
month keeps the checksum Binance published and the date it was fetched.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

import numpy as np
import polars as pl
import requests

from .utils import (
    MS_PER_DAY,
    MS_PER_MINUTE,
    LogFn,
    base_asset,
    date_to_ms,
    iter_days,
    iter_months,
    month_bounds,
    ms_to_iso,
    noop_log,
    pair_symbol,
    parse_date,
    read_json,
    sha256_bytes,
    store_dir,
    utc_now,
    utc_today,
    write_json,
)

ARCHIVE_BASE = "https://data.binance.vision/data/spot"
REST_BASE_DEFAULT = "https://api.binance.com/api/v3"
INTERVAL = "1m"

RAW_COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore",
]
STORE_COLUMNS = ["open_time", "open", "high", "low", "close", "volume", "quote_volume", "trades"]
FLOAT_COLUMNS = ["open", "high", "low", "close", "volume", "quote_volume"]
PANEL_FIELDS = FLOAT_COLUMNS + ["trades"]

# Millisecond epochs are ~1.7e12 and microsecond epochs ~1.7e15 for the 2020s.
MICROSECOND_THRESHOLD = 10**14


class DataError(RuntimeError):
    """Raised when data needed for a computation is missing or unusable."""


# --------------------------------------------------------------------------- parsing
def normalize_open_time(values: np.ndarray) -> np.ndarray:
    """Convert microsecond timestamps to milliseconds; leave millisecond ones alone."""
    values = np.asarray(values, dtype=np.int64)
    return np.where(values > MICROSECOND_THRESHOLD, values // 1000, values)


def _to_store_frame(df: pl.DataFrame) -> pl.DataFrame:
    """Select the stored columns with fixed dtypes and millisecond timestamps."""
    ts = pl.col("open_time").cast(pl.Int64)
    return (
        df.select(
            pl.when(ts > MICROSECOND_THRESHOLD).then(ts // 1000).otherwise(ts).alias("open_time"),
            *[pl.col(c).cast(pl.Float64) for c in FLOAT_COLUMNS],
            pl.col("trades").cast(pl.Int64),
        )
        .unique(subset=["open_time"], keep="last")
        .sort("open_time")
    )


def parse_kline_csv(raw: bytes) -> pl.DataFrame:
    """Parse a Binance kline CSV (with or without a header row) into the store schema."""
    if not raw.strip():
        return _empty_frame()
    has_header = not raw.lstrip()[:1].isdigit()
    df = pl.read_csv(io.BytesIO(raw), has_header=has_header, new_columns=None if has_header else RAW_COLUMNS)
    if has_header:
        df = df.rename(dict(zip(df.columns, RAW_COLUMNS)))
    return _to_store_frame(df)


def _empty_frame() -> pl.DataFrame:
    schema = {"open_time": pl.Int64, **{c: pl.Float64 for c in FLOAT_COLUMNS}, "trades": pl.Int64}
    return pl.DataFrame(schema=schema)


# --------------------------------------------------------------------------- HTTP
def _http_get(url: str, *, params: dict | None = None, timeout: int = 60, retries: int = 3) -> requests.Response | None:
    """GET with retries. Returns ``None`` for 400/404 (missing file / unknown symbol)."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            if resp.status_code in (400, 404):
                return None
            if resp.status_code in (418, 429):  # rate limited: back off and retry
                time.sleep(2 + 3 * attempt)
                continue
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(1 + 2 * attempt)
    raise DataError(f"request failed after {retries} attempts: {url} ({last_error})")


def archive_url(pair: str, granularity: str, stamp: str) -> str:
    """URL of a monthly (``stamp=YYYY-MM``) or daily (``YYYY-MM-DD``) kline archive."""
    return f"{ARCHIVE_BASE}/{granularity}/klines/{pair}/{INTERVAL}/{pair}-{INTERVAL}-{stamp}.zip"


def fetch_archive(pair: str, granularity: str, stamp: str) -> tuple[pl.DataFrame, dict] | None:
    """Download and parse one archive; ``None`` when Binance does not publish it."""
    url = archive_url(pair, granularity, stamp)
    resp = _http_get(url)
    if resp is None:
        return None
    raw_zip = resp.content
    digest = sha256_bytes(raw_zip)

    verified: bool | None = None
    checksum = _http_get(url + ".CHECKSUM", timeout=30)
    if checksum is not None and checksum.text.strip():
        expected = checksum.text.split()[0].strip().lower()
        verified = expected == digest
        if not verified:
            raise DataError(f"checksum mismatch for {url}")

    with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
        df = parse_kline_csv(archive.read(archive.namelist()[0]))
    meta = {"source": granularity, "stamp": stamp, "url": url, "sha256": digest,
            "checksum_verified": verified, "rows": df.height}
    return df, meta


def fetch_rest(pair: str, start_ms: int, end_ms: int) -> pl.DataFrame | None:
    """Klines from the REST API for [start_ms, end_ms]; ``None`` if the symbol is unknown."""
    base = os.getenv("BINANCE_API_BASE") or REST_BASE_DEFAULT
    rows: list[list[Any]] = []
    cursor = start_ms
    while cursor <= end_ms:
        resp = _http_get(f"{base}/klines", params={
            "symbol": pair, "interval": INTERVAL, "startTime": cursor, "endTime": end_ms, "limit": 1000,
        }, timeout=30)
        if resp is None:
            return None
        batch = resp.json()
        if not batch:
            break
        rows.extend(batch)
        cursor = int(batch[-1][0]) + MS_PER_MINUTE
        if len(batch) < 1000:
            break
    if not rows:
        return _empty_frame()
    df = pl.DataFrame(
        {name: [row[i] for row in rows] for i, name in enumerate(RAW_COLUMNS)},
        schema_overrides={c: pl.String for c in FLOAT_COLUMNS},
    )
    return _to_store_frame(df)


# --------------------------------------------------------------------------- store
def _manifest_path(sym_dir: Path) -> Path:
    return sym_dir / "manifest.json"


def _read_manifest(sym_dir: Path, pair: str) -> dict:
    path = _manifest_path(sym_dir)
    if path.exists():
        try:
            return read_json(path)
        except Exception:
            pass
    return {"symbol": pair, "interval": INTERVAL, "files": {}}


def _month_file(sym_dir: Path, pair: str, key: str) -> Path:
    return sym_dir / f"{pair}-{INTERVAL}-{key}.parquet"


def _write_month(sym_dir: Path, pair: str, key: str, frames: list[pl.DataFrame]) -> int:
    """Merge frames (plus anything already stored for the month) and write the Parquet file."""
    path = _month_file(sym_dir, pair, key)
    if path.exists():
        frames = [pl.read_parquet(path)] + frames
    merged = pl.concat(frames).unique(subset=["open_time"], keep="last").sort("open_time")
    sym_dir.mkdir(parents=True, exist_ok=True)
    merged.write_parquet(path)
    return merged.height


def download_symbol(
    symbol: str,
    start: Any,
    end: Any,
    *,
    store: Path | None = None,
    force: bool = False,
    allow_rest: bool = True,
    log: LogFn = noop_log,
) -> dict:
    """Make sure 1-minute klines for ``symbol`` cover [start, end]; returns a summary dict.

    Completed months come from the monthly archive. The current month (or a month whose
    archive is not published yet) falls back to daily archives, then to the REST API.
    """
    pair, base = pair_symbol(symbol), base_asset(symbol)
    sym_dir = (store or store_dir()) / pair
    start_d, end_d = parse_date(start), min(parse_date(end), utc_today())
    today = utc_today()
    manifest = _read_manifest(sym_dir, pair)
    summary: dict[str, Any] = {"symbol": base, "pair": pair, "months": [], "rows": 0,
                               "missing_days": [], "status": "ok"}

    for year, month in iter_months(start_d, end_d):
        key = f"{year:04d}-{month:02d}"
        first, last = month_bounds(year, month)
        wanted = [d.isoformat() for d in iter_days(max(first, start_d), min(last, end_d))]
        entry = manifest["files"].get(key) if not force else None
        if entry and (entry.get("complete") or set(wanted) <= set(entry.get("days", []))):
            summary["months"].append({"month": key, "status": "cached", "rows": entry.get("rows", 0)})
            summary["rows"] += entry.get("rows", 0)
            continue

        frames: list[pl.DataFrame] = []
        sources: list[dict] = []
        covered = set(entry.get("days", [])) if entry else set()
        complete = False

        if last < today.replace(day=1):  # the month is over: try the monthly archive
            got = fetch_archive(pair, "monthly", key)
            if got:
                frames.append(got[0])
                sources.append(got[1])
                complete = True

        if not complete:
            failures = 0
            for iso in wanted:
                if iso in covered:
                    continue
                day = parse_date(iso)
                got = fetch_archive(pair, "daily", iso) if day < today else None
                if got:
                    frames.append(got[0])
                    sources.append(got[1])
                    covered.add(iso)
                    failures = 0
                    continue
                df = fetch_rest(pair, date_to_ms(day), date_to_ms(day) + MS_PER_DAY - 1) if allow_rest else None
                if df is not None and df.height:
                    frames.append(df)
                    sources.append({"source": "rest", "stamp": iso, "rows": df.height})
                    if day < today:
                        covered.add(iso)
                    failures = 0
                    continue
                summary["missing_days"].append(iso)
                failures += 1
                if failures >= 2 and not frames:  # nothing for this symbol here: stop probing the month
                    summary["missing_days"].extend(d for d in wanted if d > iso and d not in covered)
                    break

        if not frames:
            summary["months"].append({"month": key, "status": "missing", "rows": 0})
            log(f"{pair} {key}: no data published")
            continue

        rows = _write_month(sym_dir, pair, key, frames)
        manifest["files"][key] = {
            "complete": complete,
            "days": [] if complete else sorted(covered),
            "rows": rows,
            "sources": sources,
            "downloaded_at": utc_now().isoformat(timespec="seconds"),
        }
        write_json(_manifest_path(sym_dir), manifest)
        summary["months"].append({"month": key, "status": "downloaded", "rows": rows})
        summary["rows"] += rows
        log(f"{pair} {key}: {rows:,} bars ({'monthly archive' if complete else 'daily / REST'})")

    statuses = {m["status"] for m in summary["months"]}
    if statuses == {"missing"} or not summary["months"]:
        summary["status"] = "missing"
    elif "missing" in statuses or summary["missing_days"]:
        summary["status"] = "partial"
    return summary


_listings: dict[str, date | None] = {}


def listing_date(symbol: str) -> date | None:
    """The first day ``symbol`` traded against USDT on Binance; ``None`` when Binance does not know the pair.

    Asked once per symbol and process: the answer does not change.
    """
    pair = pair_symbol(symbol)
    if pair not in _listings:
        base = os.getenv("BINANCE_API_BASE") or REST_BASE_DEFAULT
        resp = _http_get(f"{base}/klines", params={"symbol": pair, "interval": "1d", "startTime": 0, "limit": 1},
                         timeout=20)
        rows = resp.json() if resp is not None else []
        _listings[pair] = parse_date(ms_to_iso(int(rows[0][0]))) if rows else None
    return _listings[pair]


def download(
    symbols: list[str],
    start: Any,
    end: Any,
    *,
    store: Path | None = None,
    force: bool = False,
    max_workers: int = 4,
    log: LogFn = noop_log,
    progress: Callable[[int, int, str], None] | None = None,
    starts: dict[str, Any] | None = None,
) -> list[dict]:
    """Download several symbols in parallel (one thread per symbol).

    ``starts`` gives a symbol its own first day (its listing, for instance) in place of ``start``.
    """
    symbols = list(dict.fromkeys(base_asset(s) for s in symbols))
    starts = {base_asset(k): v for k, v in (starts or {}).items()}
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(symbols) or 1))) as pool:
        futures = {
            pool.submit(download_symbol, sym, starts.get(sym, start), end, store=store, force=force, log=log): sym
            for sym in symbols
        }
        for done, future in enumerate(as_completed(futures), start=1):
            sym = futures[future]
            try:
                results[sym] = future.result()
            except Exception as exc:  # keep going: one bad symbol must not sink the batch
                results[sym] = {"symbol": sym, "pair": pair_symbol(sym), "months": [], "rows": 0,
                                "missing_days": [], "status": "error", "error": str(exc)}
                log(f"{sym}: download failed - {exc}")
            if progress:
                progress(done, len(symbols), sym)
    return [results[s] for s in symbols]


def import_csv(path: str | Path, *, store: Path | None = None) -> dict:
    """Ingest a CSV written by the app's Data Download tab (``BTC-USDT_1m_<from>_to_<to>.csv``)."""
    path = Path(path)
    parts = path.stem.split("_")
    if len(parts) < 2 or parts[1] != INTERVAL:
        raise DataError(f"{path.name}: only {INTERVAL} files can be imported")
    pair = pair_symbol(parts[0])
    df = pl.read_csv(path)
    if "timestamp" not in df.columns:
        raise DataError(f"{path.name}: missing 'timestamp' column")
    df = _to_store_frame(df.rename({"timestamp": "open_time"}))
    if df.height == 0:
        return {"symbol": base_asset(pair), "pair": pair, "rows": 0, "months": []}

    sym_dir = (store or store_dir()) / pair
    manifest = _read_manifest(sym_dir, pair)
    ts = df["open_time"].to_numpy()
    months = []
    today = utc_today()
    for year, month in iter_months(parse_date(ms_to_iso(ts[0])), parse_date(ms_to_iso(ts[-1]))):
        key = f"{year:04d}-{month:02d}"
        first, last = month_bounds(year, month)
        lo, hi = date_to_ms(first), date_to_ms(last) + MS_PER_DAY
        chunk = df.filter((pl.col("open_time") >= lo) & (pl.col("open_time") < hi))
        if chunk.height == 0:
            continue
        rows = _write_month(sym_dir, pair, key, [chunk])
        entry = manifest["files"].get(key, {"complete": False, "days": [], "sources": []})
        if not entry.get("complete"):
            day_index = (chunk["open_time"].to_numpy() // MS_PER_DAY).astype(np.int64)
            days, counts = np.unique(day_index, return_counts=True)
            full = {date.fromordinal(int(d) + date(1970, 1, 1).toordinal()).isoformat()
                    for d, c in zip(days, counts) if c >= 1440}
            entry["days"] = sorted(set(entry.get("days", [])) | {d for d in full if d < today.isoformat()})
        entry["rows"] = rows
        entry.setdefault("sources", []).append({"source": "csv-import", "file": path.name, "rows": chunk.height})
        entry["downloaded_at"] = utc_now().isoformat(timespec="seconds")
        manifest["files"][key] = entry
        months.append({"month": key, "rows": rows})
    write_json(_manifest_path(sym_dir), manifest)
    return {"symbol": base_asset(pair), "pair": pair, "rows": df.height, "months": months}


# --------------------------------------------------------------------------- loading
def load_klines(symbol: str, start: Any, end: Any, *, store: Path | None = None,
                columns: tuple[str, ...] | None = None) -> pl.DataFrame:
    """Stored klines for ``symbol`` with open time in [start 00:00, end 24:00) UTC.

    ``columns`` limits what is read (``open_time`` must be among them); the default is every stored column.
    """
    pair = pair_symbol(symbol)
    sym_dir = (store or store_dir()) / pair
    start_d, end_d = parse_date(start), parse_date(end)
    files = [
        _month_file(sym_dir, pair, f"{y:04d}-{m:02d}")
        for y, m in iter_months(start_d, end_d)
    ]
    files = [f for f in files if f.exists()]
    if not files:
        return _empty_frame()
    lo, hi = date_to_ms(start_d), date_to_ms(end_d) + MS_PER_DAY
    return (
        pl.scan_parquet(files)
        .filter((pl.col("open_time") >= lo) & (pl.col("open_time") < hi))
        .select(list(columns) if columns else STORE_COLUMNS)
        .unique(subset=["open_time"], keep="last")
        .sort("open_time")
        .collect()
    )


def read_columns(symbol: str, start: Any, end: Any, columns: tuple[str, ...], *,
                 store: Path | None = None) -> dict[str, np.ndarray]:
    """Stored bars of ``symbol`` in [start 00:00, end 24:00) UTC as plain arrays, oldest first.

    Reads one month file at a time and keeps nothing but the arrays, which costs a fraction of
    the memory of the query in ``load_klines``: what the pipeline needs for a year of minutes.
    ``open_time`` is always returned.
    """
    pair = pair_symbol(symbol)
    sym_dir = (store or store_dir()) / pair
    start_d, end_d = parse_date(start), parse_date(end)
    lo, hi = date_to_ms(start_d), date_to_ms(end_d) + MS_PER_DAY
    names = ["open_time"] + [c for c in columns if c != "open_time"]
    parts: dict[str, list[np.ndarray]] = {name: [] for name in names}
    for year, month in iter_months(start_d, end_d):
        path = _month_file(sym_dir, pair, f"{year:04d}-{month:02d}")
        if not path.exists():
            continue
        frame = pl.read_parquet(path, columns=names)
        ts = frame["open_time"].to_numpy()
        keep = (ts >= lo) & (ts < hi)
        for name in names:
            parts[name].append(np.array(frame[name].to_numpy()[keep]))   # a copy: the frame can be dropped
        del frame
    out = {name: (np.concatenate(chunks) if chunks else np.empty(0, dtype=np.int64 if name == "open_time" else np.float64))
           for name, chunks in parts.items()}
    ts = out["open_time"]
    if len(ts) > 1 and not np.all(np.diff(ts) > 0):   # overlapping files: keep the last bar of each minute, in order
        _, last = np.unique(ts[::-1], return_index=True)
        order = len(ts) - 1 - last
        out = {name: values[order] for name, values in out.items()}
    return out


def span(symbols: list[str], start: Any, end: Any, *, store: Path | None = None) -> dict[str, tuple[int, int] | None]:
    """Open time of the first and last stored bar of each symbol inside [start, end]; ``None`` when nothing is stored."""
    start_d, end_d = parse_date(start), parse_date(end)
    lo, hi = date_to_ms(start_d), date_to_ms(end_d) + MS_PER_DAY
    out: dict[str, tuple[int, int] | None] = {}
    for sym in dict.fromkeys(base_asset(s) for s in symbols):
        pair = pair_symbol(sym)
        sym_dir = (store or store_dir()) / pair
        files = [f for f in (_month_file(sym_dir, pair, f"{y:04d}-{m:02d}") for y, m in iter_months(start_d, end_d))
                 if f.exists()]
        out[sym] = None
        if files:
            row = (pl.scan_parquet(files)
                   .filter((pl.col("open_time") >= lo) & (pl.col("open_time") < hi))
                   .select(pl.col("open_time").min().alias("first"), pl.col("open_time").max().alias("last"),
                           pl.len().alias("bars"))
                   .collect())
            if row["bars"][0]:
                out[sym] = (int(row["first"][0]), int(row["last"][0]))
    return out


@dataclass
class Panel:
    """Several symbols aligned on one event clock.

    ``ts`` holds the bar open times that Binance actually published for at least one
    symbol (no synthetic minutes). ``data[field]`` is a (bars, symbols) array. Bars a
    symbol did not print are forward-filled from its previous close and flagged in
    ``filled``; they carry zero volume and zero trades, so their return is 0.
    """

    symbols: list[str]
    ts: np.ndarray
    data: dict[str, np.ndarray]
    filled: np.ndarray
    quality: dict[str, Any] = field(default_factory=dict)

    @property
    def n_bars(self) -> int:
        return int(self.ts.shape[0])

    def index(self, symbol: str) -> int:
        return self.symbols.index(base_asset(symbol))

    def has(self, symbol: str) -> bool:
        return base_asset(symbol) in self.symbols

    def get(self, name: str, symbol: str) -> np.ndarray:
        return self.data[name][:, self.index(symbol)]

    def subset(self, mask: np.ndarray) -> "Panel":
        """Rows selected by a boolean mask or an index array (quality stats are not recomputed)."""
        return Panel(
            symbols=list(self.symbols),
            ts=self.ts[mask],
            data={k: v[mask] for k, v in self.data.items()},
            filled=self.filled[mask],
            quality=self.quality,
        )


def _forward_fill(values: np.ndarray) -> np.ndarray:
    """Forward-fill NaNs along axis 0 of a 1-D array (leading NaNs stay NaN)."""
    mask = np.isnan(values)
    idx = np.where(~mask, np.arange(len(values)), 0)
    np.maximum.accumulate(idx, out=idx)
    return values[idx]


def load_panel(
    symbols: list[str],
    start: Any,
    end: Any,
    *,
    store: Path | None = None,
    require: bool = True,
) -> Panel:
    """Load and align symbols over [start, end]. Symbols with no data raise unless ``require=False``."""
    symbols = list(dict.fromkeys(base_asset(s) for s in symbols))
    frames: dict[str, pl.DataFrame] = {}
    missing = []
    for sym in symbols:
        df = load_klines(sym, start, end, store=store)
        if df.height == 0:
            missing.append(sym)
        else:
            frames[sym] = df
    if missing and require:
        raise DataError(
            f"no stored data for {', '.join(missing)} between {parse_date(start)} and {parse_date(end)}; "
            "download it first (Data Download tab or `python -m crypto_compare download-data`)"
        )
    if not frames:
        raise DataError("no data available for the requested symbols and dates")

    present = [s for s in symbols if s in frames]
    clock = np.unique(np.concatenate([frames[s]["open_time"].to_numpy() for s in present]))
    n_bars, n_sym = len(clock), len(present)
    data = {name: np.full((n_bars, n_sym), np.nan) for name in PANEL_FIELDS}
    filled = np.ones((n_bars, n_sym), dtype=bool)
    expected = int((date_to_ms(parse_date(end)) + MS_PER_DAY - date_to_ms(parse_date(start))) // MS_PER_MINUTE)
    quality: dict[str, Any] = {"symbols": {}}

    for j, sym in enumerate(present):
        df = frames[sym]
        pos = np.searchsorted(clock, df["open_time"].to_numpy())
        filled[pos, j] = False
        for name in PANEL_FIELDS:
            data[name][pos, j] = df[name].to_numpy().astype(np.float64)
        close = _forward_fill(data["close"][:, j])
        gap = filled[:, j] & ~np.isnan(close)
        for name in ("open", "high", "low"):
            data[name][gap, j] = close[gap]
        data["close"][:, j] = close
        for name in ("volume", "quote_volume", "trades"):
            data[name][gap, j] = 0.0
        trades = df["trades"].to_numpy()
        quality["symbols"][sym] = {
            "bars": int(df.height),
            "expected_bars": expected,
            "coverage": round(df.height / expected, 6) if expected else 0.0,
            "missing_bars": int(n_bars - df.height),
            "zero_trade_bars": int((trades == 0).sum()),
            "zero_trade_pct": round(float((trades == 0).mean()) * 100, 3),
            "total_trades": int(trades.sum()),
            "first": ms_to_iso(df["open_time"][0]),
            "last": ms_to_iso(df["open_time"][-1]),
        }

    steps = np.diff(clock)
    quality["bars"] = n_bars
    quality["expected_bars"] = expected
    quality["clock_gaps"] = int((steps != MS_PER_MINUTE).sum())
    quality["longest_gap_minutes"] = int(steps.max() // MS_PER_MINUTE) if len(steps) else 0
    quality["missing_symbols"] = missing
    return Panel(symbols=present, ts=clock, data=data, filled=filled, quality=quality)


# --------------------------------------------------------------------------- inventory
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{1,20}$")


def stored_size(symbol: str, *, store: Path | None = None) -> int:
    """Bytes on disk of one symbol's stored bars (0 when nothing is stored)."""
    sym_dir = (store or store_dir()) / pair_symbol(symbol)
    return sum(f.stat().st_size for f in sym_dir.glob("*") if f.is_file()) if sym_dir.is_dir() else 0


def delete_symbol(symbol: str, *, store: Path | None = None) -> dict:
    """Remove every stored bar of ``symbol``. Returns what was removed; ``months`` is 0 when nothing was stored."""
    base = base_asset(symbol)
    if not SYMBOL_PATTERN.match(base):
        raise DataError(f"not a coin symbol: {symbol!r}")
    root = (store or store_dir()).resolve()
    sym_dir = (root / pair_symbol(base)).resolve()
    if sym_dir.parent != root:                      # never anything outside the store
        raise DataError(f"not a coin symbol: {symbol!r}")
    if not sym_dir.is_dir():
        return {"symbol": base, "months": 0, "bytes": 0}
    months = len(list(sym_dir.glob("*.parquet")))
    size = stored_size(base, store=store)
    shutil.rmtree(sym_dir)
    return {"symbol": base, "months": months, "bytes": size}


def inventory(*, store: Path | None = None) -> list[dict]:
    """One row per stored symbol (bars, date range, trade count), computed with DuckDB."""
    root = store or store_dir()
    if not root.exists() or not any(root.glob("*/*.parquet")):
        return []
    import duckdb

    pattern = (root / "*" / "*.parquet").as_posix()
    con = duckdb.connect()
    try:
        rows = con.execute(
            "SELECT filename, count(*) AS bars, min(open_time) AS first_ms, max(open_time) AS last_ms, "
            "sum(trades) AS trades, sum(quote_volume) AS quote_volume "
            "FROM read_parquet(?, filename = true) GROUP BY filename",
            [pattern],
        ).fetchall()
    finally:
        con.close()

    by_symbol: dict[str, dict] = {}
    for filename, bars, first_ms, last_ms, trades, quote_volume in rows:
        pair = Path(filename).parent.name
        item = by_symbol.setdefault(pair, {
            "symbol": base_asset(pair), "pair": pair, "bars": 0, "files": 0, "months": [],
            "first_ms": first_ms, "last_ms": last_ms, "trades": 0, "quote_volume": 0.0,
        })
        item["bars"] += int(bars)
        item["files"] += 1
        item["months"].append(Path(filename).stem.split("-1m-")[-1])
        item["first_ms"] = min(item["first_ms"], first_ms)
        item["last_ms"] = max(item["last_ms"], last_ms)
        item["trades"] += int(trades or 0)
        item["quote_volume"] += float(quote_volume or 0.0)
    out = []
    for item in sorted(by_symbol.values(), key=lambda r: r["symbol"]):
        item["months"] = sorted(item["months"])
        item["first"] = ms_to_iso(item["first_ms"])
        item["last"] = ms_to_iso(item["last_ms"])
        out.append(item)
    return out


def coverage(symbols: list[str], start: Any, end: Any, *, store: Path | None = None) -> dict[str, dict]:
    """Share of the expected minutes that is stored for each symbol over [start, end]."""
    start_d, end_d = parse_date(start), parse_date(end)
    expected = int((date_to_ms(end_d) + MS_PER_DAY - date_to_ms(start_d)) // MS_PER_MINUTE)
    lo, hi = date_to_ms(start_d), date_to_ms(end_d) + MS_PER_DAY
    out = {}
    for sym in dict.fromkeys(base_asset(s) for s in symbols):
        pair = pair_symbol(sym)
        sym_dir = (store or store_dir()) / pair
        files = [f for f in (_month_file(sym_dir, pair, f"{y:04d}-{m:02d}") for y, m in iter_months(start_d, end_d))
                 if f.exists()]
        bars = 0
        if files:  # count only: far cheaper than loading the bars
            bars = int(pl.scan_parquet(files)
                       .filter((pl.col("open_time") >= lo) & (pl.col("open_time") < hi))
                       .select(pl.len()).collect().item())
        out[sym] = {"bars": bars, "expected_bars": expected,
                    "coverage": round(bars / expected, 4) if expected else 0.0}
    return out
