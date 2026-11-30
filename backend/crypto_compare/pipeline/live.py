"""Step 4, live: a saved strategy read on the bars that have just closed. Nothing here places orders.

For every timeframe of the strategy the latest closed bars of the leader and the coins are
fetched from the exchange, turned into the same inputs used in training, and checked for a
Bitcoin impact. When one of the strategy's patterns fires for a coin, the read-out gives the
direction, the probability the model puts on it, and the stop and the three targets as prices.
Signals from the last bars are followed bar by bar so the screen shows what became of them.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..ml_model import BinaryModel
from ..utils import pair_symbol
from . import store
from .bars import LIVE_SOURCE, TIMEFRAMES, Bars, bars_from_klines, step_ms
from .builder import ladder_prices
from .events import (BASE_PATTERNS, FEATURES, PATTERN_KEYS, WARMUP, Events, entry_delay_seconds, find, impact_scores,
                     pattern_labels)
from .training import calibrated

KLINES = 1000            # bars fetched per coin: the warm-up plus the window that is watched
# One-second bars are not read live. The exchange hands out a thousand bars a request, and the usual
# move of a second is measured over hours of them; watching seconds needs a streaming feed, not a poll.
NOT_LIVE = ("1s",)
WATCH_BARS = 96          # signals from this many bars back are shown and followed
MONITOR_BARS = 48        # the leader's last moves shown beside the threshold

# fetch(pair, interval, limit) -> raw klines, or None for a pair the exchange does not know
Fetch = Callable[[str, str, int], list[list[Any]] | None]
_models: dict[tuple[str, str], BinaryModel] = {}


def fetch_bars(symbols: list[str], timeframe: str, fetch: Fetch, now_ms: int, quote: str = "USDT") -> Bars:
    """The latest closed bars of ``symbols`` (the leader first) on one clock."""
    interval, group = LIVE_SOURCE[timeframe]

    def one(symbol: str) -> list[list[Any]] | None:
        try:
            rows = fetch(pair_symbol(symbol, quote), interval, KLINES)
            return rows if group == 1 or not rows else merge_klines(rows, group, step_ms(timeframe))
        except Exception:
            return None     # one coin failing must not blank the screen; it is simply left out

    with ThreadPoolExecutor(max_workers=min(8, len(symbols))) as pool:
        raw = dict(zip(symbols, pool.map(one, symbols)))
    if not raw[symbols[0]]:
        raise RuntimeError(f"no recent {timeframe} bars for {symbols[0]}")
    return bars_from_klines(raw, timeframe, now_ms)


def merge_klines(rows: list[list[Any]], group: int, step: int) -> list[list[Any]]:
    """Klines of a shorter interval joined into bars of ``step`` ms (10-minute bars from 5-minute ones).

    Only a bar whose ``group`` parts are all there is kept, except the newest, which may still be forming.
    """
    out: dict[int, list[list[Any]]] = {}
    for row in rows:
        out.setdefault(int(row[0]) // step * step, []).append(row)
    newest = max(out) if out else 0
    merged = []
    for opened in sorted(out):
        parts = out[opened]
        if len(parts) < group and opened != newest:
            continue
        merged.append([opened, parts[0][1], max(float(p[2]) for p in parts), min(float(p[3]) for p in parts),
                       parts[-1][4], sum(float(p[5]) for p in parts), opened + step - 1,
                       sum(float(p[7]) for p in parts), 0, 0, 0, 0])
    return merged


def _model(training_id: str, timeframe: str, base: Path | None) -> BinaryModel:
    key = (str(base), f"{training_id}/{timeframe}")
    if key not in _models:
        _models[key] = BinaryModel.load(store.folder("training", training_id, base) / "models" / f"{timeframe}.json")
    return _models[key]


def follow_trade(bars: Bars, col: int, first: int, entry: float, unit: float, side: int, ladder: dict[str, Any],
                 weights: list[float], cost: float) -> dict[str, Any]:
    """What became of a trade entered at the open of bar ``first``, read bar by bar.

    Inside a bar the order of prices is unknown, so the stop is checked before the targets:
    the same cautious rule as in the backtest, which reads the path minute by minute.
    """
    prices = ladder_prices(entry, unit, side, ladder)
    stop, targets = prices["stop"], prices["targets"]
    left, gained, filled = 1.0, 0.0, 0
    state, moved = "open", False
    last = min(first + ladder["hold_bars"], bars.n_bars) - 1
    k = first
    for k in range(first, last + 1):
        high, low = bars.high[k, col], bars.low[k, col]
        if not (np.isfinite(high) and np.isfinite(low)):
            continue
        hit_stop = low <= stop if side > 0 else high >= stop
        if hit_stop:
            gained += left * side * (stop / entry - 1.0)
            left, state = 0.0, ("even" if moved else "stopped")
            break
        while filled < 3 and (high >= targets[filled] if side > 0 else low <= targets[filled]):
            gained += weights[filled] * side * (targets[filled] / entry - 1.0)
            left -= weights[filled]
            filled += 1
            if filled == 1 and ladder["breakeven"]:
                stop, moved = entry, True
        if filled == 3:
            left, state = 0.0, "target"
            break
    if state == "open" and first + ladder["hold_bars"] <= bars.n_bars:   # the holding time is over
        close = bars.close[last, col]
        gained += left * side * (close / entry - 1.0)
        left, state = 0.0, "timed"
    current = bars.close[min(k, bars.n_bars - 1), col]
    open_result = gained + left * side * (current / entry - 1.0)
    return {
        "state": state, "targets_hit": filled, "stop_moved": moved,
        "result": float(gained - cost) if state != "open" else None,
        "running": float(open_result - cost) if state == "open" else None,
        "bars_in": int(min(bars.n_bars - first, ladder["hold_bars"])),
        # the bar in which the trade ended; the coin is free for the next signal from the bar after it
        "last_bar": int(k) if state != "open" else None,
    }


def monitor(bars: Bars, leader: str, threshold: float) -> dict[str, Any]:
    """The leader's latest bar against the impact threshold."""
    move, score = impact_scores(bars, leader)
    step = bars.step_ms
    last = bars.n_bars - 1
    b = bars.index(leader)
    latest = float(score[last]) if np.isfinite(score[last]) else None
    recent = slice(max(0, bars.n_bars - MONITOR_BARS), None)
    return {
        "timeframe": bars.timeframe, "bar_close_ms": int(bars.ts[last] + step),
        "next_close_ms": int(bars.ts[last] + 2 * step), "price": float(bars.close[last, b]),
        "move": float(np.expm1(move[last])) if np.isfinite(move[last]) else None, "score": latest,
        "threshold": float(threshold),
        "impact": None if latest is None or abs(latest) < threshold else ("up" if latest > 0 else "down"),
        "typical_move": float(abs(move[last] / score[last])) if latest else None,
        "recent": [[int(t + step), None if not np.isfinite(s) else float(s)]
                   for t, s in zip(bars.ts[recent], score[recent])],
    }


def signals_of(bars: Bars, events: Events, p_up: np.ndarray, items: list[dict[str, Any]], *,
               calibration: dict[str, list[float]], weights: list[float], cost: float,
               delay: int = 0) -> list[dict[str, Any]]:
    """Every watched event that belongs to one of the strategy's patterns, newest first.

    The read-out trades the way the backtest did. The entry is ``delay`` seconds after the bar
    closed: when that is a whole number of bars it is the close of a later bar; otherwise the
    path inside a bar is not fetched, so the open of the next bar stands in for it. And a coin holds one
    trade of a pattern at a time: a case that comes while the earlier trade is open is left out.
    (A trade that began before the watched bars is not known and cannot block one.)
    """
    step = bars.step_ms
    last = bars.n_bars - 1
    shift = int(delay) // TIMEFRAMES[bars.timeframe]    # whole bars between the close and the entry
    out = []
    for item in items:
        side = 1 if item["side"] == "buy" else -1
        ladder = item["ladder"]
        free_from: dict[int, int] = {}     # coin -> the first impact bar at which it can take this pattern again
        rows = np.nonzero(events.patterns[:, PATTERN_KEYS.index(item["pattern"])] & (events.bar > last - WATCH_BARS))[0]
        for i in rows:                     # oldest first
            bar, col = int(events.bar[i]), int(events.col[i])
            raw = float(p_up[i] if side > 0 else 1.0 - p_up[i])
            passes = raw >= ladder["min_confidence"]
            if passes and bar < free_from.get(col, 0):
                continue
            sure = float(calibrated(p_up[i], calibration))
            if shift:
                fresh, first = bar + shift > last, bar + shift + 1
                entry = float(bars.close[last if fresh else bar + shift, col])
            else:
                fresh, first = bar == last, bar + 1
                entry = float(bars.close[bar, col] if fresh else bars.open[bar + 1, col])
            if not np.isfinite(entry) or entry <= 0:
                continue
            unit = float(events.unit[i])
            prices = ladder_prices(entry, unit, side, ladder)
            signal = {
                "id": f"{bars.timeframe}-{item['pattern']}-{events.symbols[col]}-{int(events.time_ms[i])}",
                "timeframe": bars.timeframe, "symbol": events.symbols[col], "pattern": item["pattern"],
                "label": item["label"], "side": item["side"], "time_ms": int(events.time_ms[i]),
                "age_bars": last - bar, "fresh": fresh,
                "probability": sure if side > 0 else 1.0 - sure,      # how often calls like this were right
                "model_probability": raw, "min_confidence": ladder["min_confidence"],
                "passes": passes,
                "leader_move": float(np.expm1(events.lead_ret[i])), "coin_move": float(np.expm1(events.coin_ret[i])),
                "entry": entry, "stop": prices["stop"], "targets": prices["targets"], "unit": unit,
                "stop_pct": -ladder["stop"] * unit, "target_pcts": [t * unit for t in ladder["targets"]],
                "hold_bars": ladder["hold_bars"], "entry_delay_seconds": int(delay),
                "expires_ms": int(events.time_ms[i] + int(delay) * 1000 + ladder["hold_bars"] * step),
                "edge": bool(item["edge"]),
            }
            ended = None
            if fresh:
                signal.update(state="new", targets_hit=0, stop_moved=False, result=None, running=None, bars_in=0)
            else:
                followed = follow_trade(bars, col, first, entry, unit, side, ladder, weights, cost)
                ended = followed.pop("last_bar")
                signal.update(followed)
            if passes:                     # the coin is taken until this trade has ended: the next entry comes after that
                free_from[col] = last + 1 if ended is None else ended - shift
            out.append(signal)
    return sorted(out, key=lambda s: (-s["time_ms"], -s["model_probability"]))


def last_impact(bars: Bars, events: Events, p_up: np.ndarray, items: list[dict[str, Any]], *,
                calibration: dict[str, list[float]]) -> dict[str, Any] | None:
    """Every coin at the latest impact among the watched bars, most likely to rise first.

    This is the whole board, not only the strategy's patterns: what each coin did in the impact
    bar, the chance of a rise the test puts on it, and whether the strategy trades it.
    """
    last = bars.n_bars - 1
    watched = events.bar > last - WATCH_BARS
    if not watched.any():
        return None
    bar = int(events.bar[watched].max())
    rows = np.nonzero(events.bar == bar)[0]
    up = bool(events.direction[rows[0]] > 0)
    labels = pattern_labels()
    base = [PATTERN_KEYS.index(f"{'up' if up else 'down'}_{name}") for name in BASE_PATTERNS]
    traded = {item["pattern"]: item["side"] for item in items}
    coins = []
    for i in rows:
        mine = [PATTERN_KEYS[k] for k in base if events.patterns[i, k]]
        signals = [key for k, key in enumerate(PATTERN_KEYS) if events.patterns[i, k] and key in traded]
        coins.append({
            "symbol": events.symbols[int(events.col[i])], "chance_up": float(calibrated(p_up[i], calibration)),
            "model_chance_up": float(p_up[i]), "coin_move": float(np.expm1(events.coin_ret[i])),
            "response": labels[mine[0]]["kind"] if mine else None,
            "signal": traded[signals[0]] if signals else None,
        })
    coins.sort(key=lambda coin: -coin["model_chance_up"])
    return {
        "time_ms": int(events.time_ms[rows[0]]), "age_bars": last - bar, "impact": "up" if up else "down",
        "leader_move": float(np.expm1(events.lead_ret[rows[0]])), "coins": coins,
    }


def read(strategy: dict[str, Any], training: dict[str, Any], fetch: Fetch, now_ms: int, *,
         timeframes: list[str] | None = None, base: Path | None = None,
         bars_of: Callable[[str], Bars] | None = None) -> dict[str, Any]:
    """The live read-out of a strategy: the leader against the threshold, and the signals of the last bars.

    ``bars_of`` lets the caller supply (cached) bars per timeframe; by default they are fetched.
    """
    settings = strategy["settings"]
    symbols = [settings["leader"]] + settings["coins"]
    cost = float(settings["cost_bps"]) / 1e4
    usable = [item for item in strategy["items"] if item.get("status") == "ok"]
    built = [tf for tf in TIMEFRAMES if any(item["timeframe"] == tf for item in usable)]
    wanted = [tf for tf in built if tf not in NOT_LIVE and (not timeframes or tf in timeframes)]
    out: dict[str, Any] = {"strategy_id": strategy["id"], "now_ms": int(now_ms), "leader": settings["leader"],
                           "timeframes": {}, "signals": [], "errors": {},
                           "unwatched": [tf for tf in built if tf in NOT_LIVE]}
    for tf in wanted:
        try:
            bars = bars_of(tf) if bars_of else fetch_bars(symbols, tf, fetch, now_ms)
            if bars.n_bars <= WARMUP + 1:
                raise RuntimeError(f"only {bars.n_bars} closed {tf} bars; {WARMUP + 2} are needed")
            out["timeframes"][tf] = {**monitor(bars, settings["leader"], settings["threshold"]), "last_impact": None}
            events = find(bars, settings["leader"], settings["threshold"])
            if not events.n:
                continue
            model = _model(strategy["training_id"], tf, base)
            if (model.feature_names or list(FEATURES)) != list(FEATURES):
                raise RuntimeError("the saved model was trained with other inputs; train again")
            follow = model.predict_proba(events.features)
            p_up = np.where(events.direction > 0, follow, 1.0 - follow)
            mine = [item for item in usable if item["timeframe"] == tf]
            calibration = training["timeframes"][tf]["calibration"]
            out["timeframes"][tf]["last_impact"] = last_impact(bars, events, p_up, mine, calibration=calibration)
            out["signals"] += signals_of(bars, events, p_up, mine, calibration=calibration,
                                         weights=settings["ladder"]["weights"], cost=cost,
                                         delay=entry_delay_seconds(settings))
        except Exception as exc:   # one timeframe failing leaves the others on the screen
            out["errors"][tf] = str(exc)
    out["signals"].sort(key=lambda s: (-s["time_ms"], -s["model_probability"]))
    closed = [s for s in out["signals"] if s["passes"] and s["result"] is not None]
    out["recent"] = {
        "signals": sum(1 for s in out["signals"] if s["passes"]), "closed": len(closed),
        "wins": sum(1 for s in closed if s["result"] > 0),
        "net": float(np.mean([s["result"] for s in closed])) if closed else None,
        "open": sum(1 for s in out["signals"] if s["passes"] and s["state"] in ("open", "new")),
    }
    return out
