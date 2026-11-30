"""Step 3, the strategy builder: a stop-loss and three take-profit levels for each chosen pattern.

For every chosen pattern and timeframe the builder searches a grid of trade plans: direction,
stop distance, three targets, how long to stay in, whether to move the stop to the entry once
the first target is hit, and how sure the model must be. Distances are multiples of the coin's
typical move over the time the trade may stay open (its typical bar move times the square root
of the number of bars), so one plan fits a calm coin and a wild one, a short hold and a long one.

A plan that looks best on the data it was picked from proves nothing. So the search is
repeated walk-forward: for each test month the plan is picked on the months before it and
then traded on that month, on the one-minute path. Only those unseen months decide whether a
strategy has a tested edge. The plan picked on all the data is the one that goes live.

Inside a minute the order of prices is unknown, so a stop and a target touched in the same
minute count as the stop. A coin holds one trade of a pattern at a time.
"""
from __future__ import annotations

import itertools
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .._jit import njit
from ..utils import MS_PER_DAY, downsample_index, utc_now
from . import store
from .bars import TIMEFRAMES, Minutes, base_of, load_market
from .events import MAX_HOLD, PATTERN_KEYS, entry_delay_seconds, pattern_labels
from .stats import rules, trade_summary
from .training import fold_windows, load_cases

INF = 1 << 30
TP1, TP2, TP3, STOPPED, EVEN, TIMED = 1, 2, 4, 8, 16, 32
EQUITY_POINTS = 240

LogFn = Callable[[str], None]
Progress = Callable[[float, str, str], None]


# --------------------------------------------------------------------------- kernels
@njit
def _touch_times(high, low, close, entry_idx, col, entry, unit, side, targets, stops, hold_minutes):  # pragma: no cover
    """Per case and holding time: the first minute each target and each stop distance is touched.

    ``targets`` and ``stops`` are ``[holding times, levels]`` in typical bar moves. ``t_back`` is
    the first minute, after a target was reached, at which the price is back at the entry.
    ``held`` is the result of simply holding to each exit time. Results are in typical bar
    moves, in the direction of the trade. Nothing after a holding time has run out is recorded.
    """
    n = entry_idx.shape[0]
    nh, nt, ns = hold_minutes.shape[0], targets.shape[1], stops.shape[1]
    span = hold_minutes[nh - 1]
    total = close.shape[0]
    t_fav = np.full((n, nh, nt), INF, dtype=np.int32)
    t_adv = np.full((n, nh, ns), INF, dtype=np.int32)
    t_back = np.full((n, nh, nt), INF, dtype=np.int32)
    held = np.full((n, nh), np.nan)
    valid = np.zeros(n, dtype=np.bool_)
    for i in range(n):
        e = entry_idx[i]
        c = col[i]
        start = entry[i]
        u = unit[i]
        if e + span >= total or not (start > 0.0) or not (u > 0.0):
            continue
        valid[i] = True
        for k in range(1, span + 1):
            hi = high[e + k, c]
            lo = low[e + k, c]
            if side > 0:
                fav = (hi / start - 1.0) / u
                adv = (1.0 - lo / start) / u
            else:
                fav = (1.0 - lo / start) / u
                adv = (hi / start - 1.0) / u
            for h in range(nh):
                if k > hold_minutes[h]:
                    continue
                for j in range(nt):
                    if t_fav[i, h, j] == INF:
                        if fav >= targets[h, j]:
                            t_fav[i, h, j] = k
                    elif t_back[i, h, j] == INF and adv >= 0.0:
                        t_back[i, h, j] = k
                for j in range(ns):
                    if t_adv[i, h, j] == INF and adv >= stops[h, j]:
                        t_adv[i, h, j] = k
        for h in range(nh):
            held[i, h] = side * (close[e + hold_minutes[h], c] / start - 1.0) / u
    return t_fav, t_adv, t_back, held, valid


@njit
def _trade(t1, t2, t3, t_stop, t_even, held, stop, tp1, tp2, tp3, w1, w2, w3, breakeven, limit):  # pragma: no cover
    """One trade: (result in typical moves, what happened as bit flags, minutes in the trade)."""
    if t_stop > limit:
        t_stop = INF
    if t1 > limit:
        t1 = INF
    if t2 > limit:
        t2 = INF
    if t3 > limit:
        t3 = INF
    result = 0.0
    flags = 0
    minutes = limit
    if t1 < t_stop:                       # first target filled before the stop
        result += w1 * tp1
        left = 1.0 - w1
        flags |= TP1
        if breakeven:
            stop_time = t_even if t_even <= limit else INF
            stop_level = 0.0
            stop_flag = EVEN
        else:
            stop_time = t_stop
            stop_level = -stop
            stop_flag = STOPPED
        if t2 < stop_time:
            result += w2 * tp2
            left -= w2
            flags |= TP2
            if t3 < stop_time:
                result += w3 * tp3
                left -= w3
                flags |= TP3
                minutes = t3
        if left > 1e-9:
            if stop_time < INF:
                result += left * stop_level
                flags |= stop_flag
                minutes = stop_time
            else:
                result += left * held
                flags |= TIMED
    elif t_stop < INF:                    # stopped out with the whole position
        result = -stop
        flags = STOPPED
        minutes = t_stop
    else:                                 # neither: closed when the time was up
        result = held
        flags = TIMED
    return result, flags, minutes


@njit
def _score(t_fav, t_adv, t_back, held, valid, unit, conf, group, n_groups, plans, hold_minutes, targets, stops,
           weights, cost):  # pragma: no cover
    """Per plan and month: number of trades, sum and sum of squares of their results after costs."""
    out = np.zeros((plans.shape[0], n_groups, 3))
    for c in range(plans.shape[0]):
        s, a, b, d, h = int(plans[c, 0]), int(plans[c, 1]), int(plans[c, 2]), int(plans[c, 3]), int(plans[c, 4])
        breakeven = plans[c, 5] > 0.5
        bar = plans[c, 6]
        limit = hold_minutes[h]
        for i in range(unit.shape[0]):
            g = group[i]
            if g < 0 or not valid[i] or conf[i] < bar:
                continue
            result, _, _ = _trade(t_fav[i, h, a], t_fav[i, h, b], t_fav[i, h, d], t_adv[i, h, s], t_back[i, h, a], held[i, h],
                                  stops[h, s], targets[h, a], targets[h, b], targets[h, d], weights[0], weights[1],
                                  weights[2], breakeven, limit)
            net = result * unit[i] - cost
            out[c, g, 0] += 1.0
            out[c, g, 1] += net
            out[c, g, 2] += net * net
    return out


@njit
def _simulate(order, t_fav, t_adv, t_back, held, valid, unit, conf, col, entry_idx, plan, hold_minutes, targets,
              stops, weights, cost):  # pragma: no cover
    """Trade one plan over the cases in ``order`` (sorted by coin, then time); a coin holds one trade at a time."""
    n = unit.shape[0]
    taken = np.zeros(n, dtype=np.bool_)
    net = np.zeros(n)
    flags = np.zeros(n, dtype=np.int64)
    minutes = np.zeros(n, dtype=np.int64)
    s, a, b, d, h = int(plan[0]), int(plan[1]), int(plan[2]), int(plan[3]), int(plan[4])
    breakeven = plan[5] > 0.5
    bar = plan[6]
    limit = hold_minutes[h]
    last_col = -1
    busy_until = -1
    for q in range(order.shape[0]):
        i = order[q]
        if col[i] != last_col:
            last_col = col[i]
            busy_until = -1
        if not valid[i] or conf[i] < bar or entry_idx[i] < busy_until:
            continue
        result, what, spent = _trade(t_fav[i, h, a], t_fav[i, h, b], t_fav[i, h, d], t_adv[i, h, s], t_back[i, h, a], held[i, h],
                                     stops[h, s], targets[h, a], targets[h, b], targets[h, d], weights[0], weights[1],
                                     weights[2], breakeven, limit)
        taken[i] = True
        net[i] = result * unit[i] - cost
        flags[i] = what
        minutes[i] = spent
        busy_until = entry_idx[i] + spent
    return taken, net, flags, minutes


# --------------------------------------------------------------------------- the grid
def clean_grid(raw: dict[str, Any]) -> dict[str, Any]:
    """Validated search grid: holding times in bars; stops and targets in typical moves over the holding time."""
    stops = sorted({float(v) for v in raw["stops"]})
    targets = sorted({float(v) for v in raw["targets"]})
    holds = sorted({int(v) for v in raw["holds"]})
    weights = [float(v) for v in raw["weights"]]
    confidence = sorted({float(v) for v in raw.get("confidence", [0.0])})
    if not stops or min(stops) <= 0:
        raise ValueError("stop distances must be positive")
    if len(targets) < 3 or min(targets) <= 0:
        raise ValueError("at least three positive target distances are needed")
    if not holds or min(holds) < 1 or max(holds) > MAX_HOLD:
        raise ValueError(f"holding times must be between 1 and {MAX_HOLD} bars")
    if len(weights) != 3 or min(weights) <= 0 or abs(sum(weights) - 1.0) > 1e-6:
        raise ValueError("the three target shares must be positive and add up to 1")
    if min(confidence) < 0 or max(confidence) >= 1:
        raise ValueError("confidence bars must be between 0 and 1")
    return {"stops": stops, "targets": targets, "holds": holds, "weights": weights, "confidence": confidence,
            "min_trades": int(raw.get("min_trades", 100))}


def plans_of(grid: dict[str, Any]) -> np.ndarray:
    """Every plan of the grid: (stop, target 1, target 2, target 3, hold, breakeven, confidence bar) as indices."""
    rows = [(s, a, b, c, h, even, bar)
            for s in range(len(grid["stops"]))
            for a, b, c in itertools.combinations(range(len(grid["targets"])), 3)
            for h in range(len(grid["holds"]))
            for even in (0.0, 1.0)
            for bar in grid["confidence"]]
    return np.asarray(rows, dtype=np.float64)


def levels(grid: dict[str, Any], name: str) -> np.ndarray:
    """``[holding times, levels]``: the grid's distances in typical bar moves, one row per holding time."""
    return np.array([[value * math.sqrt(hold) for value in grid[name]] for hold in grid["holds"]])


def describe_plan(plan: np.ndarray, side: int, grid: dict[str, Any], unit: float, bar_seconds: int) -> dict[str, Any]:
    """A plan in the words a trader uses.

    ``stop`` and ``targets`` are in typical bar moves: what the live read-out multiplies a coin's
    typical move by. ``stop_x`` and ``targets_x`` are the same distances as multiples of the
    typical move over the holding time, the way the grid states them.
    """
    hold = grid["holds"][int(plan[4])]
    scale = math.sqrt(hold)
    stop = grid["stops"][int(plan[0])]
    targets = [grid["targets"][int(plan[k])] for k in (1, 2, 3)]
    return {
        "side": "buy" if side > 0 else "sell",
        "ladder": {"stop": stop * scale, "targets": [t * scale for t in targets], "hold_bars": hold,
                   "breakeven": bool(plan[5] > 0.5), "min_confidence": float(plan[6]),
                   "stop_x": stop, "targets_x": targets},
        # the same distances for a coin with the typical move of this pattern's cases
        "typical": {"unit": unit, "hold_move": unit * scale, "stop": stop * scale * unit,
                    "targets": [t * scale * unit for t in targets], "hold_seconds": hold * bar_seconds},
    }


def _best(stats: dict[int, np.ndarray], upto: int, min_trades: int) -> tuple[int, int, float, float] | None:
    """(side, plan, mean result, t-statistic) of the plan with the most reliable profit on the months before ``upto``."""
    best: tuple[int, int, float, float] | None = None
    for side, table in stats.items():
        total = table[:, :upto].sum(axis=1)
        n = total[:, 0]
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = total[:, 1] / n
            variance = total[:, 2] / n - mean * mean
            t = np.where((n >= min_trades) & (variance > 0), mean / np.sqrt(variance / n), -np.inf)
        k = int(np.argmax(t))
        if np.isfinite(t[k]) and (best is None or t[k] > best[3]):
            best = (side, k, float(mean[k]), float(t[k]))
    return best


# --------------------------------------------------------------------------- results
def trade_stats(net: np.ndarray, flags: np.ndarray, minutes: np.ndarray, time_ms: np.ndarray, fold: np.ndarray,
                col: np.ndarray, symbols: list[str], *, cost: float, days: float,
                min_days: int | None = None, path_ms: int = 60_000) -> dict[str, Any]:
    """Everything worth knowing about a list of trades, oldest first."""
    order = np.argsort(time_ms, kind="stable")
    net, flags, minutes, time_ms, fold, col = (v[order] for v in (net, flags, minutes, time_ms, fold, col))
    out = trade_summary(net, time_ms, fold, cost=cost, min_days=min_days)
    n = out["n"]
    out.update(per_day=n / days if days > 0 else None, total=None, avg_win=None, avg_loss=None, profit_factor=None,
               tp_rates=[None, None, None], stop_rate=None, even_rate=None, time_rate=None, avg_minutes=None,
               max_drawdown=None, equity=[], by_month=[], by_coin={})
    if n == 0:
        return out
    wins, losses = net[net > 0], net[net <= 0]
    curve = np.cumsum(net)
    keep = downsample_index(n, EQUITY_POINTS)
    out.update(
        total=float(net.sum()),
        avg_win=float(wins.mean()) if len(wins) else None, avg_loss=float(losses.mean()) if len(losses) else None,
        profit_factor=float(wins.sum() / -losses.sum()) if len(losses) and losses.sum() < 0 else None,
        tp_rates=[float(((flags & bit) > 0).mean()) for bit in (TP1, TP2, TP3)],
        stop_rate=float(((flags & STOPPED) > 0).mean()), even_rate=float(((flags & EVEN) > 0).mean()),
        time_rate=float(((flags & TIMED) > 0).mean()), avg_minutes=float(minutes.mean() * path_ms / 60_000),
        max_drawdown=float((np.maximum.accumulate(np.maximum(curve, 0.0)) - curve).max()),
        equity=[[int(time_ms[i]), float(curve[i])] for i in keep],
    )
    for k in np.unique(fold):
        mine = fold == k
        out["by_month"].append({"start_ms": int(time_ms[mine].min()), "n": int(mine.sum()),
                                "net": float(net[mine].mean()), "total": float(net[mine].sum())})
    for j in np.unique(col):
        mine = col == j
        out["by_coin"][symbols[j]] = {"n": int(mine.sum()), "net": float(net[mine].mean()),
                                      "win_rate": float((net[mine] > 0).mean())}
    return out


def build_item(cases: dict[str, np.ndarray], minutes: Minutes, symbols: list[str], timeframe: str, key: str,
               windows: list[tuple[int, int]], grid: dict[str, Any], cost: float, delay: int = 0,
               min_days: int | None = None) -> dict[str, Any]:
    """Search, walk-forward test and final plan for one pattern on one timeframe.

    ``delay`` is the entry delay of the cases in seconds: a trade ends that long after the
    impact bar closed, plus its holding time. Trades are followed on the path of ``minutes``,
    step by step (seconds on a one-second base).
    """
    step = minutes.steps(timeframe)
    labels = pattern_labels()[key]
    pick = (cases["patterns"][:, PATTERN_KEYS.index(key)] & (cases["fold"] >= 0) & np.isfinite(cases["p_up"])
            & np.isfinite(cases["entry"]))
    base = {"timeframe": timeframe, "pattern": key, **labels, "cases": int(pick.sum()), "weights": grid["weights"]}
    if pick.sum() < grid["min_trades"]:
        return {**base, "status": "too_few", "edge": False,
                "note": f"only {int(pick.sum())} cases in the test months; {grid['min_trades']} are needed"}

    entry_idx = np.ascontiguousarray(cases["entry_idx"][pick])
    col = np.ascontiguousarray(cases["col"][pick])
    entry = np.ascontiguousarray(cases["entry"][pick])
    unit = np.ascontiguousarray(cases["unit"][pick])
    time_ms, fold, p_up = cases["time_ms"][pick], cases["fold"][pick], cases["p_up"][pick]
    folds = np.unique(fold)
    position = np.searchsorted(folds, fold)                      # months numbered 0, 1, 2, ... in time order
    hold_minutes = np.asarray(grid["holds"], dtype=np.int64) * step
    targets, stops = levels(grid, "targets"), levels(grid, "stops")
    weights = np.asarray(grid["weights"])
    plans = plans_of(grid)
    # a trade that is still open when its month ends would tell the next month's search about that month
    month_end = np.array([w[1] for w in windows], dtype=np.int64)[fold]
    settled = time_ms + int(delay) * 1000 + int(hold_minutes[-1]) * minutes.step_ms <= month_end
    group = np.where(settled, position, -1).astype(np.int64)

    paths, stats = {}, {}
    for side in (1, -1):
        paths[side] = _touch_times(minutes.high, minutes.low, minutes.close, entry_idx, col, entry, unit, side,
                                   targets, stops, hold_minutes)
        conf = np.ascontiguousarray(p_up if side > 0 else 1.0 - p_up)
        stats[side] = _score(*paths[side], unit, conf, group, len(folds), plans, hold_minutes, targets, stops,
                             weights, cost)
    order_all = np.lexsort((entry_idx, col)).astype(np.int64)
    span_days = max(1.0, (time_ms.max() - time_ms.min()) / MS_PER_DAY)

    def run_plan(side: int, plan: np.ndarray, rows: np.ndarray):
        conf = np.ascontiguousarray(p_up if side > 0 else 1.0 - p_up)
        return _simulate(np.ascontiguousarray(rows), *paths[side], unit, conf, col, entry_idx, plan, hold_minutes,
                         targets, stops, weights, cost)

    # ---- walk-forward: each month is traded with the plan that was best on the months before it
    taken_all = np.zeros(len(unit), dtype=bool)
    net_all, flags_all, minutes_all = np.zeros(len(unit)), np.zeros(len(unit), dtype=np.int64), np.zeros(len(unit), dtype=np.int64)
    months = []
    for k in range(1, len(folds)):
        choice = _best(stats, k, grid["min_trades"])
        month = {"start_ms": int(windows[folds[k]][0]), "traded": False}
        if choice is not None and choice[2] > 0:
            side, plan_index = choice[0], choice[1]
            rows = order_all[position[order_all] == k]
            taken, net, flags, spent = run_plan(side, plans[plan_index], rows)
            taken_all |= taken
            net_all[taken], flags_all[taken], minutes_all[taken] = net[taken], flags[taken], spent[taken]
            month.update(traded=True, side="buy" if side > 0 else "sell", plan=int(plan_index), trades=int(taken.sum()))
        months.append(month)

    final = _best(stats, len(folds), grid["min_trades"])
    if final is None:
        return {**base, "status": "too_few", "edge": False,
                "note": "no plan had enough trades to be judged; lower the confidence bar or use a longer period"}
    side, plan_index, _, _ = final
    plan = plans[plan_index]
    taken, net, flags, spent = run_plan(side, plan, order_all)
    in_sample = trade_stats(net[taken], flags[taken], spent[taken], time_ms[taken], fold[taken], col[taken],
                            symbols, cost=cost, days=span_days, min_days=min_days, path_ms=minutes.step_ms)
    tested_days = max(1.0, (time_ms.max() - windows[folds[1]][0]) / MS_PER_DAY) if len(folds) > 1 else 1.0
    oos = trade_stats(net_all[taken_all], flags_all[taken_all], minutes_all[taken_all], time_ms[taken_all],
                      fold[taken_all], col[taken_all], symbols, cost=cost, days=tested_days, min_days=min_days,
                      path_ms=minutes.step_ms)
    traded = [m for m in months if m["traded"]]
    same = [m for m in traded if m["plan"] == plan_index and m["side"] == ("buy" if side > 0 else "sell")]
    oos.update(months_tested=len(months), months_traded=len(traded),
               same_plan_share=len(same) / len(traded) if traded else None)

    # how the result changes with the stop and the first target, the rest of the plan as chosen
    total = stats[side].sum(axis=1)
    surface = np.full((len(grid["stops"]), len(grid["targets"]) - 2), np.nan)
    for s in range(len(grid["stops"])):
        for a in range(len(grid["targets"]) - 2):
            match = ((plans[:, 0] == s) & (plans[:, 1] == a) & (plans[:, 4] == plan[4]) & (plans[:, 5] == plan[5])
                     & (plans[:, 6] == plan[6]) & (total[:, 0] > 0))
            if match.any():
                surface[s, a] = float((total[match, 1] / total[match, 0]).mean())
    return {
        **base, "status": "ok", **describe_plan(plan, side, grid, float(np.median(unit)), TIMEFRAMES[timeframe]),
        "profitable_in_sample": bool(in_sample["net"] is not None and in_sample["net"] > 0),
        "in_sample": in_sample, "oos": oos, "edge": bool(oos["edge"]), "months": months,
        "surface": {"stops": grid["stops"], "targets": grid["targets"][:-2], "net": surface},
        "_trades": (net_all[taken_all], time_ms[taken_all], fold[taken_all]),
    }


def run(training_id: str, raw: dict[str, Any], defaults: dict[str, Any], *, base: Path | None = None,
        data_store: Path | None = None, log: LogFn = lambda _: None,
        progress: Progress = lambda *_: None) -> dict[str, Any]:
    """Build a strategy from the chosen patterns of a saved training. Returns the saved document."""
    started = time.perf_counter()
    training = store.load("training", training_id, base)
    if training is None:
        raise ValueError("the training was not found; train first")
    settings = training["settings"]
    chosen = []
    for item in raw.get("patterns") or []:
        tf, key = item.get("timeframe"), item.get("pattern")
        if tf not in training["timeframes"] or key not in PATTERN_KEYS:
            raise ValueError(f"unknown pattern: {tf} {key}")
        if (tf, key) not in chosen:
            chosen.append((tf, key))
    if not chosen:
        raise ValueError("choose at least one pattern")
    grid = clean_grid({**defaults["ladder"], **(raw.get("ladder") or {})})
    min_days = settings.get("min_days")           # fewer days are asked of a short history tested week by week
    cost_bps = float(raw.get("cost_bps", settings["cost_bps"]))
    if not 0 <= cost_bps <= 200:
        raise ValueError("the round-trip cost must be between 0 and 200 basis points")
    cost = cost_bps / 1e4

    symbols = [settings["leader"]] + settings["coins"]
    timeframes = [tf for tf in TIMEFRAMES if any(tf == c[0] for c in chosen)]
    progress(0.03, "loading bars", f"{len(symbols)} coins")
    # the saved cases point into the path the training was made on: load that one, whatever is built here
    market = load_market(symbols, settings["start"], settings["end"], timeframes, store=data_store,
                         base=base_of(settings["timeframes"]))
    if market.start_ms != training["data"]["start_ms"]:
        raise ValueError("the stored bars no longer match the training; train again")
    windows = fold_windows(market.start_ms, training["data"]["end_ms"], min_train_days=settings["min_train_days"],
                           test_days=settings["test_days"])
    plans = len(plans_of(grid)) * 2
    log(f"searching {plans:,} trade plans for each of {len(chosen)} patterns, cost {cost_bps:g} bps a round trip")
    items = []
    cases_by_tf: dict[str, dict[str, np.ndarray]] = {}
    for i, (tf, key) in enumerate(chosen):
        progress(0.08 + 0.9 * i / len(chosen), "building", f"{tf}: {pattern_labels()[key]['label']}")
        if tf not in cases_by_tf:
            cases_by_tf[tf] = load_cases(training_id, tf, base)
        item = build_item(cases_by_tf[tf], market.minutes, symbols, tf, key, windows, grid, cost, min_days=min_days,
                          delay=entry_delay_seconds(settings))
        items.append(item)
        if item["status"] != "ok":
            log(f"{tf} {item['label']}: {item['note']}")
            continue
        ladder, oos = item["ladder"], item["oos"]
        log(f"{tf} {item['label']}: {item['side']}, stop {ladder['stop_x']:g}, targets "
            f"{' / '.join(f'{t:g}' for t in ladder['targets_x'])} x the typical move over {ladder['hold_bars']} bars; "
            + (f"unseen months: {oos['n']:,} trades, {oos['net'] * 100:+.2f}% each after costs"
               if oos["n"] else "no unseen month was worth trading"))

    by_timeframe = {}
    for tf in timeframes:
        parts = [item.pop("_trades") for item in items if item["timeframe"] == tf and "_trades" in item]
        if parts:
            net, when, fold = (np.concatenate([p[k] for p in parts]) for k in range(3))
            by_timeframe[tf] = {**trade_summary(net, when, fold, cost=cost, min_days=min_days),
                                "total": float(net.sum()) if len(net) else 0.0,
                                "patterns": len(parts)}
    for item in items:
        item.pop("_trades", None)

    usable = [item for item in items if item["status"] == "ok"]
    # a tested edge first, then strategies that traded (by reliability), then those no month was worth trading
    ranked = sorted(usable, key=lambda item: (not item["edge"], item["oos"]["n"] == 0, -(item["oos"]["t_stat"] or 0.0)))
    name = (raw.get("name") or "").strip()[:60]
    document = {
        "id": store.new_id("strategy", base), "kind": "strategy", "training_id": training_id,
        "analysis_id": training.get("analysis_id"), "name": name or None,
        "created_at": utc_now().isoformat(timespec="seconds"),
        "settings": {**{k: settings[k] for k in ("leader", "coins", "start", "end", "threshold", "min_train_days",
                                                 "test_days")},
                     "delay_seconds": entry_delay_seconds(settings), "base": base_of(settings["timeframes"]),
                     "cost_bps": cost_bps, "ladder": grid, "plans": plans},
        "rules": {**rules(), "min_days": min_days}, "items": items, "by_timeframe": by_timeframe,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }
    best = ranked[0] if ranked else None
    document["summary"] = {
        "coins": settings["coins"], "timeframes": timeframes, "cost_bps": cost_bps,
        "threshold": settings["threshold"], "delay_seconds": entry_delay_seconds(settings),
        "patterns": len(items), "built": len(usable), "edges": sum(item["edge"] for item in usable),
        "trades": sum(item["oos"]["n"] for item in usable),
        "best": None if best is None else {
            "timeframe": best["timeframe"], "label": best["label"], "side": best["side"],
            "net": best["oos"]["net"], "t_stat": best["oos"]["t_stat"], "edge": best["edge"]},
    }
    store.save("strategy", document, base)
    progress(1.0, "done", "")
    return document


def ladder_prices(entry: float, unit: float, side: int, ladder: dict[str, Any]) -> dict[str, Any]:
    """The stop and the three targets of a trade as prices."""
    return {"stop": entry * (1.0 - side * ladder["stop"] * unit),
            "targets": [entry * (1.0 + side * t * unit) for t in ladder["targets"]]}

