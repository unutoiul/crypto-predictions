"""Step 2, training: which patterns have paid, and how much a percentage is worth.

Two things are learned from the cases the study found, and both are tested the same way:
trained on the past, scored on the following month they have not seen, month after month.

* **Patterns.** Each named pattern is traded in the direction that paid before the test month
  began, held for ``REF_HORIZON`` bars, and charged the round-trip cost. The ranking is that
  result, best first.
* **The model.** One LightGBM classifier per timeframe gives the probability that the coin
  goes on in Bitcoin's direction. Its unseen probabilities are sorted into groups and each
  group is asked whether trading it paid. That is what the percentages on the live screen
  are worth.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..ml_model import BinaryModel, classification_scores
from ..utils import MS_PER_DAY, MS_PER_MINUTE, ms_to_iso, utc_now
from . import store
from .analysis import events_of
from .bars import TIMEFRAMES, Market, load_market, step_ms
from .events import (FEATURES, HORIZONS, PATTERN_KEYS, REF_HORIZON, Events, entry_delay_seconds, feature_labels,
                     pattern_labels)
from . import stats
from .stats import isotonic, rules, trade_summary

MIN_TRAIN_CASES = 500     # cases a model needs before its first test month
MIN_SIDE_CASES = 30       # cases a pattern needs before its direction is taken from the past
ML_BAR = 0.55             # the model "agrees" with a trade from this probability
BUCKETS = 10
STUB_DAYS = 7             # a last test window shorter than this joins the month before it

LogFn = Callable[[str], None]
Progress = Callable[[float, str, str], None]


def fold_windows(start_ms: int, end_ms: int, *, min_train_days: int, test_days: int) -> list[tuple[int, int]]:
    """Test windows ``(start, end)`` in epoch ms: one after another from the end of the first training span."""
    out, lo = [], int(start_ms) + int(min_train_days) * MS_PER_DAY
    while lo < end_ms:
        hi = min(lo + int(test_days) * MS_PER_DAY, int(end_ms))
        out.append((lo, hi))
        lo = hi
    if len(out) >= 2 and out[-1][1] - out[-1][0] < STUB_DAYS * MS_PER_DAY:
        out[-2] = (out[-2][0], out[-1][1])
        out.pop()
    return out


def outcome_wait_ms(timeframe: str, delay_seconds: int = 0) -> int:
    """How long after an event its outcome is known: the entry delay, then the bars the trade is held."""
    return int(delay_seconds) * 1000 + REF_HORIZON * step_ms(timeframe)


def test_plan(start_ms: int, end_ms: int, defaults: dict[str, Any]) -> dict[str, int]:
    """The first training span, the length of a test window and the days an edge needs, for a period.

    A long history is tested month by month after four months that only train. One-second
    bars cover a month or two: that is tested the way the paper tests it, week by week, after a
    first span of 40% of the period (at least a week), and an edge then needs trades on 60% of
    the tested days instead of on sixty of them.
    """
    days = (int(end_ms) - int(start_ms)) / MS_PER_DAY
    train, test = int(defaults["min_train_days"]), int(defaults["test_days"])
    if days >= train + 2 * test:
        return {"min_train_days": train, "test_days": test, "min_days": stats.MIN_DAYS}
    train = max(7, int(round(days * 0.4)))
    tested = max(0.0, days - train)
    return {"min_train_days": train, "test_days": 7, "min_days": max(5, min(stats.MIN_DAYS, int(tested * 0.6)))}


def _model(settings: dict[str, Any]) -> BinaryModel:
    return BinaryModel(settings.get("model"), seed=int(settings.get("seed", 42)),
                       num_threads=int(settings.get("num_threads", 4)), feature_names=list(FEATURES))


def walk_forward(events: Events, windows: list[tuple[int, int]], settings: dict[str, Any],
                 progress: Callable[[int, int], None] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Unseen probabilities of "the coin goes on in Bitcoin's direction", and the test window of every event.

    The model that scores a window is trained only on events whose outcome was known before
    the window began. Events before the first window, or in a window the model could not be
    trained for, keep NaN.
    """
    known = np.isfinite(events.follow)
    wait = outcome_wait_ms(events.timeframe, entry_delay_seconds(settings))
    p = np.full(events.n, np.nan)
    fold = np.full(events.n, -1, dtype=np.int64)
    for k, (lo, hi) in enumerate(windows):
        test = (events.time_ms >= lo) & (events.time_ms < hi)
        fold[test] = k
        train = known & (events.time_ms + wait <= lo)
        if train.sum() >= MIN_TRAIN_CASES and test.any():
            model = _model(settings).fit(events.features[train], events.follow[train])
            p[test] = model.predict_proba(events.features[test])
        if progress:
            progress(k + 1, len(windows))
    return p, fold


def probability_groups(p_up: np.ndarray, gross: np.ndarray, time_ms: np.ndarray, fold: np.ndarray,
                       cost: float, min_days: int | None = None) -> tuple[list[dict[str, Any]], dict[str, list[float]]]:
    """Unseen forecasts sorted into equally filled groups, most bearish first.

    Each group is traded the way its forecasts point (the bearish half short, the bullish half
    long). Also returns the map from a raw probability to how often such forecasts were right,
    forced to rise with the probability.
    """
    cuts = np.unique(np.quantile(p_up, np.arange(1, BUCKETS) / BUCKETS))
    which = np.searchsorted(cuts, p_up, side="right")
    groups = []
    for b in range(len(cuts) + 1):
        pick = which == b
        if not pick.any():
            continue
        side = 1.0 if b >= (len(cuts) + 1) / 2 else -1.0
        net = side * gross[pick] - cost
        summary = trade_summary(net, time_ms[pick], fold[pick], cost=cost, min_days=min_days)
        groups.append({
            "index": b, "side": "buy" if side > 0 else "sell",
            "p_lo": float(cuts[b - 1]) if b > 0 else 0.0, "p_hi": float(cuts[b]) if b < len(cuts) else 1.0,
            "p_mean": float(p_up[pick].mean()), "up_rate": float((gross[pick] > 0).mean()),
            "move": float(gross[pick].mean()), **summary,
        })
    rates = isotonic(np.array([g["up_rate"] for g in groups]), np.array([g["n"] for g in groups], dtype=np.float64))
    return groups, {"p": [g["p_mean"] for g in groups], "rate": [float(r) for r in rates]}


def calibrated(p_up: np.ndarray | float, calibration: dict[str, list[float]]) -> np.ndarray:
    """A raw probability -> how often forecasts like it were right in the walk-forward test."""
    return np.interp(p_up, calibration["p"], calibration["rate"])


def pattern_table(events: Events, p_up: np.ndarray, fold: np.ndarray, windows: list[tuple[int, int]], *,
                  cost: float, days: float, delay: int = 0, min_days: int | None = None) -> list[dict[str, Any]]:
    """Every named pattern: what followed it, and what trading it returned on months not seen.

    In each test month a pattern is traded in the direction that paid on its earlier cases:
    the direction comes from the past, never from the month being scored.
    """
    labels = pattern_labels()
    ref = HORIZONS.index(REF_HORIZON)
    gross_all = np.expm1(events.fwd)                    # the coin's price move at every horizon
    gross = gross_all[:, ref]
    wait = outcome_wait_ms(events.timeframe, delay)
    table = []
    for i, key in enumerate(PATTERN_KEYS):
        pick = events.patterns[:, i]
        known = pick & np.isfinite(gross)
        row: dict[str, Any] = {
            "key": key, **labels[key], "n": int(pick.sum()), "per_day": float(pick.sum() / days),
            "moves": [float(np.nanmean(gross_all[pick, h])) if np.isfinite(gross_all[pick, h]).any() else None
                      for h in range(len(HORIZONS))],
            "up_rate": float((gross[known] > 0).mean()) if known.any() else None,
            "side": None, "hit_rate": None, "by_month": [], "by_coin": {},
        }
        if known.sum() >= MIN_SIDE_CASES:
            row["side"] = "buy" if gross[known].mean() > 0 else "sell"
        net = np.full(events.n, np.nan)
        side_of = np.zeros(events.n)
        for k, (lo, _) in enumerate(windows):
            past = known & (events.time_ms + wait <= lo)
            test = known & (fold == k)
            if past.sum() < MIN_SIDE_CASES or not test.any():
                continue
            side = 1.0 if gross[past].mean() > 0 else -1.0
            net[test] = side * gross[test] - cost
            side_of[test] = side
            row["by_month"].append({"start_ms": int(lo), "n": int(test.sum()), "net": float(net[test].mean()),
                                    "side": "buy" if side > 0 else "sell"})
        taken = np.isfinite(net)
        row["oos"] = trade_summary(net[taken], events.time_ms[taken], fold[taken], cost=cost, min_days=min_days)
        if taken.any():
            row["hit_rate"] = float((side_of[taken] * gross[taken] > 0).mean())
            for j in np.unique(events.col[taken]):
                mine = taken & (events.col == j)
                row["by_coin"][events.symbols[j]] = {"n": int(mine.sum()), "net": float(net[mine].mean())}
        agreed = taken & np.isfinite(p_up)
        agreed &= np.where(side_of > 0, p_up, 1.0 - p_up) >= ML_BAR
        row["ml"] = {**trade_summary(net[agreed], events.time_ms[agreed], fold[agreed], cost=cost, min_days=min_days),
                     "share": float(agreed.sum() / taken.sum()) if taken.any() else None}
        table.append(row)
    return sorted(table, key=lambda r: (not r["oos"]["edge"], -(r["oos"]["t_stat"] or 0.0)))


def train_timeframe(events: Events, windows: list[tuple[int, int]], settings: dict[str, Any], target: Path, *,
                    progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """Walk-forward test, pattern table and final model of one timeframe; writes the model and the cases."""
    cost = float(settings["cost_bps"]) / 1e4
    min_days = settings.get("min_days")
    p, fold = walk_forward(events, windows, settings, progress)
    p_up = np.where(events.direction > 0, p, 1.0 - p)
    ref = HORIZONS.index(REF_HORIZON)
    gross = np.expm1(events.fwd[:, ref])
    scored = np.isfinite(p) & np.isfinite(events.follow)
    if scored.sum() < MIN_TRAIN_CASES:
        raise ValueError(f"{events.timeframe}: too little history to test (only {int(scored.sum())} cases after the "
                         "first training span); use a longer period")
    scores = classification_scores(events.follow[scored].astype(np.int32), p[scored])
    groups, calibration = probability_groups(p_up[scored], gross[scored], events.time_ms[scored], fold[scored], cost,
                                             min_days)
    folds = []
    for k, (lo, hi) in enumerate(windows):
        mine = scored & (fold == k)
        if mine.sum() < 50 or len(np.unique(events.follow[mine])) < 2:
            continue
        folds.append({"index": k, "start_ms": int(lo), "end_ms": int(hi), "rows": int(mine.sum()),
                      "auc": classification_scores(events.follow[mine].astype(np.int32), p[mine])["auc"]})
    days = max(1.0, events.usable_bars * step_ms(events.timeframe) / MS_PER_DAY)
    patterns = pattern_table(events, p_up, fold, windows, cost=cost, days=days,
                             delay=entry_delay_seconds(settings), min_days=min_days)

    known = np.isfinite(events.follow)
    model = _model(settings).fit(events.features[known], events.follow[known])
    model.save(target / "models" / f"{events.timeframe}.json")
    labels = feature_labels()
    importance = sorted(({"name": name, "label": labels.get(name, name), "share": share}
                         for name, share in model.importance().items()), key=lambda item: -item["share"])
    target.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        target / f"cases_{events.timeframe}.npz", bar=events.bar, col=events.col, time_ms=events.time_ms,
        direction=events.direction, unit=events.unit, entry_idx=events.entry_idx, entry=events.entry,
        fwd=events.fwd, patterns=events.patterns, p_up=p_up, fold=fold)
    return {
        "events": events.n, "impact_bars": events.impact_bars, "scored": int(scored.sum()),
        "auc": scores["auc"], "accuracy": scores["accuracy"], "follow_rate": scores["base_rate"],
        "up_rate": float((gross[scored] > 0).mean()),
        "groups": groups, "calibration": calibration, "folds": folds, "importance": importance,
        "patterns": patterns, "typical_move": float(np.median(events.unit)),
        "typical_ref_move": float(np.median(np.abs(gross[np.isfinite(gross)]))),
        # the first event whose outcome the final model has not been trained on
        "live_from_ms": int(events.time_ms[known].max()) + 1 if known.any() else None,
    }


def load_cases(training_id: str, timeframe: str, base: Path | None = None) -> dict[str, np.ndarray]:
    """The cases a training saved for one timeframe: what the strategy builder works on."""
    with np.load(store.folder("training", training_id, base) / f"cases_{timeframe}.npz") as data:
        return {name: data[name] for name in data.files}


def run(analysis_id: str, raw_settings: dict[str, Any], defaults: dict[str, Any], *, base: Path | None = None,
        data_store: Path | None = None, log: LogFn = lambda _: None,
        progress: Progress = lambda *_: None) -> dict[str, Any]:
    """Train on the coins, period and timeframes of a saved study. Returns the saved document."""
    started = time.perf_counter()
    study = store.load("analysis", analysis_id, base)
    if study is None:
        raise ValueError("the study was not found; run the analysis first")
    settings = {**study["settings"],
                **{key: raw_settings.get(key, defaults[key]) for key in
                   ("cost_bps", "min_train_days", "test_days", "seed", "num_threads", "model")}}
    if not 0 <= float(settings["cost_bps"]) <= 200:
        raise ValueError("the round-trip cost must be between 0 and 200 basis points")
    symbols = [settings["leader"]] + settings["coins"]
    gone = [tf for tf in settings["timeframes"] if tf not in TIMEFRAMES]
    if gone:
        raise ValueError(f"this study has {', '.join(gone)} bars, which are no longer used (the timeframes are "
                         f"{', '.join(TIMEFRAMES)}); run the study again")
    progress(0.02, "loading bars", f"{len(symbols)} coins")
    market: Market = load_market(symbols, settings["start"], settings["end"], settings["timeframes"], store=data_store)
    settings.update(test_plan(market.start_ms, market.end_ms, settings))     # weeks instead of months for a short history
    windows = fold_windows(market.start_ms, market.end_ms, min_train_days=settings["min_train_days"],
                           test_days=settings["test_days"])
    if not windows:
        raise ValueError(f"the period is shorter than the first training span of {settings['min_train_days']} days")
    training_id = store.new_id("training", base)
    target = store.folder("training", training_id, base)
    timeframes: dict[str, dict[str, Any]] = {}
    names = settings["timeframes"]
    try:
        for i, tf in enumerate(names):
            events = events_of(market, tf, settings)
            if events is None:
                raise ValueError(f"{tf}: the period is too short")
            log(f"{tf}: {events.n:,} cases from {events.impact_bars:,} impacts; testing {len(windows)} "
                f"{'weeks' if settings['test_days'] < 28 else 'months'}")
            result = train_timeframe(
                events, windows, settings, target,
                progress=lambda done, total, i=i, tf=tf: progress(0.05 + 0.95 * (i + 0.9 * done / total) / len(names),
                                                                  "testing", f"{tf}: month {done} of {total}"))
            timeframes[tf] = result
            edges = [row for row in result["patterns"] if row["oos"]["edge"]]
            log(f"{tf}: model skill {result['auc']:.3f} (0.5 is a coin flip) on {result['scored']:,} unseen cases; "
                f"{len(edges)} of {len(result['patterns'])} patterns paid after costs")
            del events
    except Exception:
        shutil.rmtree(target, ignore_errors=True)   # a half-written training must not be left behind
        raise
    ranking = sorted(({"timeframe": tf, "key": row["key"], "label": row["label"], "side": row["side"],
                       "edge": row["oos"]["edge"], "t_stat": row["oos"]["t_stat"], "net": row["oos"]["net"],
                       "n": row["oos"]["n"]}
                      for tf, result in timeframes.items() for row in result["patterns"]),
                     key=lambda r: (not r["edge"], -(r["t_stat"] or 0.0)))
    document = {
        "id": training_id, "kind": "training", "analysis_id": analysis_id,
        "created_at": utc_now().isoformat(timespec="seconds"), "settings": settings,
        "data": {"start_ms": market.start_ms, "end_ms": market.end_ms,
                 "test_from_ms": windows[0][0], "test_months": len(windows)},
        "rules": {**rules(), "min_days": settings["min_days"], "ml_bar": ML_BAR, "ref_horizon": REF_HORIZON,
                  "horizons": list(HORIZONS)},
        "timeframes": timeframes, "ranking": ranking,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }
    best = ranking[0] if ranking else None
    document["summary"] = {
        "leader": settings["leader"], "coins": settings["coins"], "start": settings["start"],
        "end": ms_to_iso(market.end_ms - MS_PER_MINUTE)[:10], "timeframes": list(timeframes),
        "threshold": settings["threshold"], "delay_seconds": entry_delay_seconds(settings),
        "test_days": settings["test_days"], "cost_bps": float(settings["cost_bps"]),
        "cases": sum(v["events"] for v in timeframes.values()),
        "patterns": len(ranking), "edges": sum(r["edge"] for r in ranking),
        "auc": {tf: v["auc"] for tf, v in timeframes.items()},
        "best": None if best is None else {k: best[k] for k in ("timeframe", "label", "side", "t_stat", "net", "edge")},
    }
    store.save("training", document, base)
    progress(1.0, "done", "")
    return document
