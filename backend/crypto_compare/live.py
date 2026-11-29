"""Live read-out of saved models (paper signals only - nothing here places orders).

For every coin with a saved entry / hold model pair, the most recent *closed* one-minute
bars of the leader and the coin are fetched from the Binance REST API, turned into the
same lagged features used in training, and scored. The output says what the strategy
would do for the minute that is starting now.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import numpy as np
import requests

from .ml_model import BinaryModel
from .preprocessing import LOOKBACK, build_features
from .utils import MS_PER_MINUTE, pair_symbol, read_json

Fetcher = Callable[[str, int], list[list[Any]] | None]

# No longer traded on Binance. Left out of the live read-out only; research runs still use their history.
DELISTED = frozenset({"BIFI", "PIVX"})


def fetch_recent_klines(pair: str, limit: int) -> list[list[Any]] | None:
    """Raw recent 1-minute klines, or ``None`` when the pair is not trading on Binance."""
    base = os.getenv("BINANCE_API_BASE") or "https://api.binance.com/api/v3"
    last_error: Exception | None = None
    for attempt in range(3):  # a failed DNS lookup or dropped connection is usually transient
        try:
            resp = requests.get(f"{base}/klines", params={"symbol": pair, "interval": "1m", "limit": limit},
                                timeout=10)
            if resp.status_code in (400, 404):
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"Binance request failed: {last_error}")


def _closed(klines: list[list[Any]], now_ms: int) -> dict[int, tuple[float, float]]:
    """``{open_time: (close, trades)}`` for bars that have finished."""
    return {int(k[0]): (float(k[4]), float(k[8])) for k in klines if int(k[6]) < now_ms}


def live_signals(models_dir: Path, *, fetch: Fetcher | None = None,
                 now_ms: int | None = None) -> dict[str, Any]:
    """Score every saved model in ``models_dir`` on the latest closed bars."""
    fetch = fetch or fetch_recent_klines
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    payloads = {p.stem: read_json(p) for p in sorted(Path(models_dir).glob("*.json")) if p.stem not in DELISTED}
    if not payloads:
        return {"signals": [], "leader": None, "as_of_ms": None, "now_ms": now_ms}
    first = next(iter(payloads.values()))
    leader, quote = first["leader"], first.get("quote", "USDT")
    limit = max(LOOKBACK[p["feature_set"]] for p in payloads.values()) + 6

    symbols = [leader] + list(payloads)
    with ThreadPoolExecutor(max_workers=min(8, len(symbols))) as pool:
        raw = dict(zip(symbols, pool.map(lambda s: _safe_fetch(fetch, pair_symbol(s, quote), limit), symbols)))

    lead_bars = _closed(raw[leader] or [], now_ms)
    out: dict[str, Any] = {"leader": leader, "now_ms": now_ms, "signals": [], "as_of_ms": None,
                           "leader_price": None, "leader_return": None}
    if len(lead_bars) < 3:
        out["error"] = f"no recent {leader} data from Binance"
        return out
    lead_ts = sorted(lead_bars)
    out["as_of_ms"] = lead_ts[-1] + MS_PER_MINUTE
    out["leader_price"] = lead_bars[lead_ts[-1]][0]
    out["leader_return"] = float(np.log(lead_bars[lead_ts[-1]][0] / lead_bars[lead_ts[-2]][0]))

    for sym, payload in payloads.items():
        item: dict[str, Any] = {
            "symbol": sym, "regime": payload.get("regime"), "status": "ok",
            "entry_threshold": payload["entry_threshold"], "hold_threshold": payload["hold_threshold"],
        }
        bars = _closed(raw[sym] or [], now_ms)
        common = [t for t in lead_ts if t in bars]
        if raw[sym] is None or len(common) < LOOKBACK[payload["feature_set"]] + 1:
            item.update(status="unavailable", note=f"{sym}/{quote} has no recent bars on Binance")
            out["signals"].append(item)
            continue
        if common[-1] != lead_ts[-1]:
            item.update(status="stale", note="the latest bar is missing for this coin")
        # One placeholder bar is appended so the last feature row describes the minute starting now.
        lead_close = np.array([lead_bars[t][0] for t in common] + [lead_bars[common[-1]][0]])
        alt_close = np.array([bars[t][0] for t in common] + [bars[common[-1]][0]])
        alt_trades = np.array([bars[t][1] for t in common] + [0.0])
        features, _ = build_features(lead_close, alt_close, alt_trades, payload["feature_set"])
        row = features[-1:]
        if not np.isfinite(row).all():
            item.update(status="unavailable", note="not enough history for the features")
            out["signals"].append(item)
            continue
        p_entry = float(BinaryModel.from_dict(payload["entry"]).predict_proba(row)[0])
        p_hold = float(BinaryModel.from_dict(payload["hold"]).predict_proba(row)[0])
        item.update({
            "price": float(alt_close[-2]),
            "bar_time_ms": common[-1],
            "leader_return": float(np.log(lead_close[-2] / lead_close[-3])),
            "alt_return": float(np.log(alt_close[-2] / alt_close[-3])),
            "last_bar_trades": int(alt_trades[-2]),
            "p_entry": p_entry, "p_hold": p_hold,
            "entry": p_entry > 0.5, "hold": p_hold > 0.5,
            "action": "enter" if p_entry > 0.5 else ("hold" if p_hold > 0.5 else "stay_out"),
        })
        out["signals"].append(item)
    return out


def _safe_fetch(fetch: Fetcher, pair: str, limit: int) -> list[list[Any]] | None:
    try:
        return fetch(pair, limit)
    except Exception:
        return None
