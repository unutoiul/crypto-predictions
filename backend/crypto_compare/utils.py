"""Common utilities: paths, time handling, seeding, JSON helpers."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
MS_PER_MINUTE = 60_000
MS_PER_DAY = 86_400_000
MINUTES_PER_YEAR = 525_600  # crypto trades 24/7

LogFn = Callable[[str], None]


# --------------------------------------------------------------------------- paths
def data_dir() -> Path:
    """Root data directory (override with CC_DATA_DIR)."""
    return Path(os.getenv("CC_DATA_DIR") or BACKEND_DIR / "data")


def store_dir(interval: str = "1m") -> Path:
    """Parquet store of one bar length ("1m" or "1s"), with one sub-folder per symbol."""
    return data_dir() / f"binance_spot_{interval}"


def reports_dir() -> Path:
    """Where runs, reports and saved models are written (override with CC_REPORTS_DIR)."""
    return Path(os.getenv("CC_REPORTS_DIR") or BACKEND_DIR / "reports")


def config_dir() -> Path:
    return BACKEND_DIR / "config"


# --------------------------------------------------------------------------- time
def parse_date(value: Any) -> date:
    """Accept ``date``, ``datetime`` or ``YYYY-MM-DD`` strings."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def date_to_ms(value: Any) -> int:
    """Epoch milliseconds (UTC) of 00:00 on the given date."""
    d = parse_date(value)
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)


def ms_to_iso(ms: int | float) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def ms_to_date(ms: int | float) -> date:
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).date()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_today() -> date:
    return utc_now().date()


def iter_days(start: date, end: date) -> Iterable[date]:
    """All days from start to end, both inclusive."""
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def iter_months(start: date, end: date) -> Iterable[tuple[int, int]]:
    """All (year, month) pairs touched by the inclusive date range."""
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m > 12:
            y, m = y + 1, 1


def month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return first, nxt - timedelta(days=1)


# --------------------------------------------------------------------------- misc
def base_asset(symbol: str, quote: str = "USDT") -> str:
    """``QKCUSDT`` / ``qkc`` / ``QKC-USDT`` -> ``QKC``."""
    s = symbol.upper().replace("-", "").replace("/", "").strip()
    return s[: -len(quote)] if s.endswith(quote) and len(s) > len(quote) else s


def pair_symbol(symbol: str, quote: str = "USDT") -> str:
    """``QKC`` / ``QKCUSDT`` -> ``QKCUSDT``."""
    return base_asset(symbol, quote) + quote


def set_seeds(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def get_logger(name: str = "crypto_compare") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logging.getLogger().handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def noop_log(_: str) -> None:
    return None


def to_jsonable(obj: Any) -> Any:
    """Recursively convert numpy / date types so ``json.dumps`` accepts them.

    Non-finite floats become ``None`` because JSON has no NaN / Infinity.
    """
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        value = float(obj)
        return value if np.isfinite(value) else None
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    return obj


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(to_jsonable(obj), indent=1), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def downsample_index(n: int, max_points: int = 400) -> np.ndarray:
    """Evenly spaced indices (always including the last one) for plotting."""
    if n <= max_points:
        return np.arange(n)
    idx = np.linspace(0, n - 1, max_points).round().astype(np.int64)
    return np.unique(idx)
