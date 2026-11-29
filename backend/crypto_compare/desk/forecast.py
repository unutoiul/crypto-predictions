"""Direction forecasts: the probability that a coin is higher in 1, 4 or 24 hours.

One LightGBM classifier per horizon is trained on every coin at once. Its inputs describe the
last hours and days of the coin, of Bitcoin and Ether, and of the whole group (momentum, relative
strength, volatility, where the price sits in its range, volume, who is the aggressor).

A probability is only worth acting on if forecasts like it made money before. So the model is
tested walk-forward: trained on the past, scored on the following month it has not seen, month
after month. The scored forecasts are sorted into buckets from most bearish to most bullish,
and each bucket is asked one question: did taking the trade pay after costs, consistently?

Timing: a forecast is made when hour ``t`` closes. The trade it implies opens at the first
price of hour ``t+1`` and closes at the last price of hour ``t+h``. Nothing after the close
of hour ``t`` enters the inputs.
"""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from ..ml_model import BinaryModel, classification_scores
from ..utils import read_json, reports_dir, utc_now, write_json
from .bars import FIELDS, HOUR_MS, HourPanel

DAY_MS = 86_400_000
LEADERS = ("BTC", "ETH")
RETURN_LAGS = (1, 2, 4, 8, 24, 72, 168)
WARMUP_HOURS = 168          # the longest look-back of any input
T_MIN = 3.0                 # a bucket must beat zero by three standard errors: ~60 buckets are tested
FOLDS_POSITIVE_MIN = 0.6    # ... and pay in at least this share of the test months
MIN_DAYS = 60               # ... over at least this many days with a signal
MARGIN = 0.5                # ... and clear the cost by half as much again: costs are an estimate, not a fact
MIN_FOLD_ROWS = 30
MIN_COIN_SIGNALS = 40

Progress = Callable[[float, str, str], None]
LogFn = Callable[[str], None]


def out_dir(root: Path | None = None) -> Path:
    return (root or reports_dir()) / "desk"


# --------------------------------------------------------------------------- inputs and outcomes
def _frames(panel: HourPanel) -> dict[str, pd.DataFrame]:
    return {name: pd.DataFrame(getattr(panel, name), columns=panel.symbols) for name in FIELDS}


def build_features(panel: HourPanel) -> tuple[list[str], np.ndarray]:
    """Inputs known when each hour closes: ``(names, array[hours, symbols, inputs])``."""
    f = _frames(panel)
    close, high, low, volume, taker = f["close"], f["high"], f["low"], f["quote_volume"], f["taker_quote"]
    log_close = np.log(close)
    hourly = log_close.diff()
    ret = {k: log_close - log_close.shift(k) for k in RETURN_LAGS}
    nothing = pd.Series(np.nan, index=close.index)

    def for_all(series: pd.Series) -> pd.DataFrame:
        """One market-wide series as an input of every coin."""
        return pd.DataFrame(np.repeat(series.to_numpy()[:, None], close.shape[1], axis=1), columns=close.columns)

    feats: dict[str, pd.DataFrame] = {f"ret_{k}": ret[k] for k in RETURN_LAGS}
    for leader, lags in ((LEADERS[0], (1, 4, 24, 168)), (LEADERS[1], (1, 24))):
        for k in lags:
            feats[f"{leader.lower()}_ret_{k}"] = for_all(ret[k][leader] if leader in close else nothing)
    lead_24 = ret[24][LEADERS[0]] if LEADERS[0] in close else nothing
    lead_168 = ret[168][LEADERS[0]] if LEADERS[0] in close else nothing
    feats["rel_24"] = ret[24].sub(lead_24, axis=0)
    feats["rel_168"] = ret[168].sub(lead_168, axis=0)

    vol_24, vol_168 = hourly.rolling(24).std(), hourly.rolling(168).std()
    feats["vol_24"], feats["vol_168"], feats["vol_ratio"] = vol_24, vol_168, vol_24 / vol_168
    feats["btc_vol_24"] = for_all(vol_24[LEADERS[0]] if LEADERS[0] in close else nothing)

    low_24, high_24 = low.rolling(24).min(), high.rolling(24).max()
    low_168, high_168 = low.rolling(168).min(), high.rolling(168).max()
    feats["range_pos_24"] = (close - low_24) / (high_24 - low_24)
    feats["range_pos_168"] = (close - low_168) / (high_168 - low_168)
    feats["dist_high_168"] = close / high_168 - 1.0

    feats["volume_z"] = np.log(volume.rolling(24).sum() / (volume.rolling(168).sum() / 7.0))
    feats["taker_1"] = taker / volume - 0.5
    feats["taker_24"] = taker.rolling(24).sum() / volume.rolling(24).sum() - 0.5

    gains, losses = hourly.clip(lower=0).rolling(14).mean(), (-hourly.clip(upper=0)).rolling(14).mean()
    feats["rsi_14"] = gains / (gains + losses)

    feats["xs_rank_24"] = ret[24].rank(axis=1, pct=True)
    feats["xs_rank_168"] = ret[168].rank(axis=1, pct=True)
    feats["mkt_ret_24"] = for_all(ret[24].median(axis=1))
    feats["breadth_24"] = for_all((ret[24] > 0).where(ret[24].notna()).mean(axis=1))

    closes_at = panel.ts + HOUR_MS
    hour_angle = 2 * np.pi * ((closes_at // HOUR_MS) % 24) / 24.0
    day_angle = 2 * np.pi * (((closes_at // DAY_MS) + 4) % 7) / 7.0   # day 0 of the epoch was a Thursday
    for name, values in (("hour_sin", np.sin(hour_angle)), ("hour_cos", np.cos(hour_angle)),
                         ("dow_sin", np.sin(day_angle)), ("dow_cos", np.cos(day_angle))):
        feats[name] = for_all(pd.Series(values))

    names = list(feats)
    stacked = np.stack([feats[name].to_numpy(dtype=np.float64) for name in names], axis=2)
    stacked[~np.isfinite(stacked)] = np.nan
    return names, stacked


def forward_returns(panel: HourPanel, horizon: int) -> np.ndarray:
    """Log return of the trade a forecast at hour ``t`` implies: first price of ``t+1`` to last price of ``t+h``."""
    out = np.full(panel.close.shape, np.nan)
    if panel.n_hours > horizon:
        with np.errstate(invalid="ignore", divide="ignore"):
            out[:-horizon] = np.log(panel.close[horizon:] / panel.open[1:panel.n_hours - horizon + 1])
    return out


def hourly_volatility(panel: HourPanel) -> np.ndarray:
    """Typical size of a one-hour move over the last week.

    Built from the median absolute move, scaled to match a standard deviation when moves are
    normal, so one freak hour (a 60% spike in a small coin) does not triple the answer.
    """
    hourly = np.log(pd.DataFrame(panel.close)).diff().abs()
    return (1.4826 * hourly.rolling(168, min_periods=48).median()).to_numpy()


def usable_rows(features: np.ndarray, names: list[str]) -> np.ndarray:
    """``[hours, symbols]``: the coin has traded long enough for its slowest input."""
    return np.isfinite(features[:, :, names.index(f"ret_{WARMUP_HOURS}")])


# --------------------------------------------------------------------------- walk-forward test
def fold_bounds(n_hours: int, horizon: int, *, test_days: int, min_train_days: int) -> list[tuple[int, int, int]]:
    """``(train_end, test_start, test_end)`` row bounds, ends exclusive.

    Training stops ``horizon`` hours before the test month begins, so no training outcome is
    still unfolding inside it.
    """
    bounds, start = [], int(min_train_days) * 24
    while start < n_hours - horizon:
        end = min(start + int(test_days) * 24, n_hours)
        bounds.append((start - horizon, start, end))
        start = end
    return bounds


def _model(settings: dict) -> BinaryModel:
    return BinaryModel(settings.get("model"), seed=int(settings.get("seed", 42)),
                       num_threads=int(settings.get("num_threads", 4)))


def walk_forward(features: np.ndarray, forward: np.ndarray, usable: np.ndarray, settings: dict, horizon: int,
                 progress: Callable[[int, int], None] | None = None) -> dict[str, np.ndarray]:
    """Out-of-sample forecasts for every test month: arrays ``row``, ``col``, ``p``, ``fwd``, ``fold``."""
    labelled = usable & np.isfinite(forward)
    bounds = fold_bounds(features.shape[0], horizon, test_days=settings["test_days"],
                         min_train_days=settings["min_train_days"])
    parts: dict[str, list[np.ndarray]] = {key: [] for key in ("row", "col", "p", "fwd", "fold")}
    for k, (train_end, start, end) in enumerate(bounds):
        train = labelled[:train_end]
        test = labelled[start:end]
        if train.sum() < 200 or not test.any():
            continue
        model = _model(settings).fit(features[:train_end][train], forward[:train_end][train] > 0)
        rows, cols = np.nonzero(test)
        parts["row"].append(rows + start)
        parts["col"].append(cols)
        parts["p"].append(model.predict_proba(features[start:end][test]))
        parts["fwd"].append(forward[start:end][test])
        parts["fold"].append(np.full(len(rows), k))
        if progress:
            progress(k + 1, len(bounds))
    if not parts["p"]:
        raise ValueError("not enough history for a walk-forward test: download more hourly bars")
    return {key: np.concatenate(values) for key, values in parts.items()}


# --------------------------------------------------------------------------- did the forecasts pay?
def mean_t_stat(values: np.ndarray, lags: int = 1) -> float:
    """t-statistic of the mean, allowing neighbouring observations to be correlated (Newey-West)."""
    x = np.asarray(values, dtype=np.float64)
    n = len(x)
    if n < 3:
        return 0.0
    d = x - x.mean()
    variance = float(d @ d) / n
    for k in range(1, min(int(lags), n - 1) + 1):
        variance += 2.0 * (1.0 - k / (lags + 1.0)) * float(d[k:] @ d[:-k]) / n
    return float(x.mean() / math.sqrt(variance / n)) if variance > 0 else 0.0


def bucket_cuts(p: np.ndarray, buckets: int) -> np.ndarray:
    """Interior cut points that split the forecasts into equally filled buckets, most bearish first."""
    return np.unique(np.quantile(p, np.arange(1, buckets) / buckets))


def bucket_of(p: np.ndarray | float, cuts: np.ndarray) -> np.ndarray:
    return np.searchsorted(cuts, p, side="right")


def trade_returns(forward: np.ndarray, side: str, cost: float) -> np.ndarray:
    """Net simple return of taking each trade long or short, after the round-trip cost."""
    gross = np.expm1(forward)
    return (gross if side == "long" else -gross) - cost


def edge_table(oos: dict[str, np.ndarray], ts: np.ndarray, cuts: np.ndarray, *, cost: float,
               horizon: int) -> list[dict[str, Any]]:
    """One row per bucket: how often it went up, what trading it returned after costs, and how reliably.

    The bullish half of the buckets is traded long and the bearish half short: the side comes
    from the forecast, never from the outcome. ``edge`` is true only when the bucket paid after
    costs with room to spare, by a wide statistical margin, in most test months.
    """
    bucket = bucket_of(oos["p"], cuts)
    day = (ts[oos["row"]] + HOUR_MS) // DAY_MS
    n_buckets = len(cuts) + 1
    table = []
    for b in range(n_buckets):
        pick = bucket == b
        n = int(pick.sum())
        side = "long" if b >= n_buckets / 2 else "short"
        row: dict[str, Any] = {
            "index": b, "side": side, "n": n,
            "p_lo": float(cuts[b - 1]) if b > 0 else 0.0, "p_hi": float(cuts[b]) if b < len(cuts) else 1.0,
        }
        if n == 0:
            table.append({**row, "edge": False})
            continue
        fwd, net = oos["fwd"][pick], trade_returns(oos["fwd"][pick], side, cost)
        days, inverse = np.unique(day[pick], return_inverse=True)
        daily = np.bincount(inverse, weights=net) / np.bincount(inverse)
        folds = [float(net[oos["fold"][pick] == k].mean()) for k in np.unique(oos["fold"][pick])
                 if (oos["fold"][pick] == k).sum() >= MIN_FOLD_ROWS]
        t_stat = mean_t_stat(daily, lags=max(1, math.ceil(horizon / 24)))
        folds_positive = float(np.mean([v > 0 for v in folds])) if folds else 0.0
        row.update(
            p_mean=float(oos["p"][pick].mean()), up_rate=float((fwd > 0).mean()),
            mean_move=float(np.expm1(fwd).mean()), net=float(net.mean()),
            win_rate=float((net > 0).mean()), t_stat=t_stat, days=int(len(days)),
            folds=len(folds), folds_positive=folds_positive,
            edge=bool(net.mean() >= MARGIN * cost and t_stat >= T_MIN and folds_positive >= FOLDS_POSITIVE_MIN
                      and len(days) >= MIN_DAYS),
        )
        table.append(row)
    return table


def _signal_summary(oos: dict[str, np.ndarray], ts: np.ndarray, table: list[dict], cuts: np.ndarray,
                    cost: float) -> dict[str, Any]:
    """What taking every forecast in an ``edge`` bucket would have returned, per side and per test month."""
    bucket = bucket_of(oos["p"], cuts)
    span_days = max(1.0, (ts[oos["row"]].max() - ts[oos["row"]].min()) / DAY_MS)
    out: dict[str, Any] = {}
    for side in ("long", "short"):
        chosen = [row["index"] for row in table if row["edge"] and row["side"] == side]
        pick = np.isin(bucket, chosen)
        if not pick.any():
            out[side] = None
            continue
        net = trade_returns(oos["fwd"][pick], side, cost)
        folds = []
        for k in np.unique(oos["fold"]):
            in_fold = oos["fold"][pick] == k
            rows = oos["row"][oos["fold"] == k]
            folds.append({"start_ms": int(ts[rows.min()]), "n": int(in_fold.sum()),
                          "net": float(net[in_fold].mean()) if in_fold.any() else None})
        out[side] = {
            "buckets": chosen, "n": int(pick.sum()), "per_day": float(pick.sum() / span_days),
            "hit_rate": float(((oos["fwd"][pick] > 0) == (side == "long")).mean()),
            "win_rate": float((net > 0).mean()), "net": float(net.mean()), "folds": folds,
        }
    return out


def validate(oos: dict[str, np.ndarray], panel: HourPanel, volatility: np.ndarray, settings: dict,
             horizon: int) -> dict[str, Any]:
    """Everything the walk-forward test says about one horizon."""
    cost = float(settings["cost_bps"]) / 1e4
    cuts = bucket_cuts(oos["p"], int(settings["buckets"]))
    table = edge_table(oos, panel.ts, cuts, cost=cost, horizon=horizon)
    scores = classification_scores((oos["fwd"] > 0).astype(np.int32), oos["p"])
    bucket = bucket_of(oos["p"], cuts)
    long_buckets = [row["index"] for row in table if row["edge"] and row["side"] == "long"]
    short_buckets = [row["index"] for row in table if row["edge"] and row["side"] == "short"]
    go_long, go_short = np.isin(bucket, long_buckets), np.isin(bucket, short_buckets)
    gross = np.expm1(oos["fwd"])

    coins = {}
    for j, symbol in enumerate(panel.symbols):
        mine = oos["col"] == j
        if mine.sum() < 100:
            continue
        signal = mine & (go_long | go_short)
        net = np.where(go_long[signal], gross[signal], -gross[signal]) - cost
        coins[symbol] = {
            "n": int(mine.sum()), "auc": classification_scores((oos["fwd"][mine] > 0).astype(np.int32), oos["p"][mine])["auc"],
            "up_rate": float((oos["fwd"][mine] > 0).mean()),
            "signals": int(signal.sum()),
            "net": float(net.mean()) if len(net) else None,
            "win_rate": float((net > 0).mean()) if len(net) else None,
        }

    sigma = volatility[oos["row"], oos["col"]] * math.sqrt(horizon)
    known = np.isfinite(sigma) & (sigma > 0)
    folds = []
    for k in np.unique(oos["fold"]):
        mine = oos["fold"] == k
        folds.append({"index": int(k), "start_ms": int(panel.ts[oos["row"][mine].min()]),
                      "end_ms": int(panel.ts[oos["row"][mine].max()] + HOUR_MS), "rows": int(mine.sum()),
                      "auc": classification_scores((oos["fwd"][mine] > 0).astype(np.int32), oos["p"][mine])["auc"]})
    return {
        "horizon": horizon, "rows": int(len(oos["p"])), "auc": scores["auc"], "accuracy": scores["accuracy"],
        "up_rate": scores["base_rate"], "calibration": scores["calibration"],
        "cuts": cuts.tolist(), "buckets": table,
        "signals": _signal_summary(oos, panel.ts, table, cuts, cost),
        "coins": coins, "folds": folds,
        "typical_move": float(np.median(np.abs(np.expm1(oos["fwd"])))),
        "band_coverage": float((np.abs(oos["fwd"][known]) <= sigma[known]).mean()) if known.any() else None,
    }


# --------------------------------------------------------------------------- train and save
def train(panel: HourPanel, settings: dict, *, root: Path | None = None, log: LogFn = lambda _: None,
          progress: Progress = lambda *_: None) -> dict[str, Any]:
    """Walk-forward test and final models for every horizon; writes ``forecast.json`` and the models."""
    started = time.perf_counter()
    names, features = build_features(panel)
    usable = usable_rows(features, names)
    volatility = hourly_volatility(panel)
    horizons = [int(h) for h in settings["horizons"]]
    target = out_dir(root)
    report: dict[str, Any] = {
        "created_at": utc_now().isoformat(timespec="seconds"), "symbols": panel.symbols, "features": names,
        "horizons": horizons, "cost_bps": float(settings["cost_bps"]),
        "data": {"start_ms": int(panel.ts[0]), "end_ms": int(panel.ts[-1] + HOUR_MS), "hours": panel.n_hours},
        "settings": {key: settings[key] for key in ("test_days", "min_train_days", "buckets", "model")},
        "rules": {"t_min": T_MIN, "folds_positive_min": FOLDS_POSITIVE_MIN, "min_days": MIN_DAYS, "margin": MARGIN},
        "validation": {}, "live_from_ms": {}, "importance": {},
    }
    for i, horizon in enumerate(horizons):
        forward = forward_returns(panel, horizon)
        log(f"{horizon}h: walk-forward test")
        oos = walk_forward(features, forward, usable, settings, horizon,
                           lambda done, total, i=i: progress((i + 0.8 * done / total) / len(horizons),
                                                             "testing", f"{horizon}h: month {done} of {total}"))
        result = validate(oos, panel, volatility, settings, horizon)
        report["validation"][str(horizon)] = result
        edges = sum(row["edge"] for row in result["buckets"])
        log(f"{horizon}h: AUC {result['auc']:.3f} on {result['rows']:,} unseen forecasts; "
            f"{edges} of {len(result['buckets'])} confidence buckets paid after costs")

        labelled = usable & np.isfinite(forward)
        model = _model(settings).fit(features[labelled], forward[labelled] > 0)
        model.feature_names = names
        model.save(target / "models" / f"h{horizon}.json")
        report["importance"][str(horizon)] = dict(zip(names, _gain_shares(model)))
        # the first forecast whose outcome the final model has not been trained on
        report["live_from_ms"][str(horizon)] = int(panel.ts[-1] + HOUR_MS - (horizon - 1) * HOUR_MS)
        progress((i + 1) / len(horizons), "training", f"{horizon}h model saved")
    report["elapsed_seconds"] = round(time.perf_counter() - started, 1)
    write_json(target / "forecast.json", report)
    return report


def _gain_shares(model: BinaryModel) -> list[float]:
    if model.booster is None:
        return []
    gain = np.asarray(model.booster.feature_importance(importance_type="gain"), dtype=np.float64)
    return (gain / gain.sum()).tolist() if gain.sum() > 0 else gain.tolist()


def load_report(root: Path | None = None) -> dict[str, Any] | None:
    path = out_dir(root) / "forecast.json"
    return read_json(path) if path.exists() else None


# --------------------------------------------------------------------------- live read-out
def _status(bucket_row: dict, coin: dict | None) -> str:
    """``edge``: the bucket paid and so did this coin's own signals; ``weak``: the bucket paid, the coin did not."""
    if not bucket_row.get("edge"):
        return "none"
    if coin and coin.get("signals", 0) >= MIN_COIN_SIGNALS and (coin.get("net") or 0) > 0:
        return "edge"
    return "weak"


def live(report: dict[str, Any], panel: HourPanel, *, root: Path | None = None) -> dict[str, Any]:
    """Forecasts for the hour that has just closed, and the record of every forecast since training."""
    names, features = build_features(panel)
    if names != report["features"]:
        raise ValueError("the saved models were trained with other inputs; train them again")
    usable = usable_rows(features, names)
    volatility = hourly_volatility(panel)
    cost = float(report["cost_bps"]) / 1e4
    last = panel.n_hours - 1
    forecasts = {symbol: {"symbol": symbol, "price": float(panel.close[last, j]) if np.isfinite(panel.close[last, j]) else None,
                          "horizons": {}} for j, symbol in enumerate(panel.symbols)}
    record: dict[str, Any] = {}

    for horizon in report["horizons"]:
        key = str(horizon)
        check = report["validation"][key]
        cuts, table = np.asarray(check["cuts"]), check["buckets"]
        model = BinaryModel.load(out_dir(root) / "models" / f"h{horizon}.json")

        # ---- now
        for j, symbol in enumerate(panel.symbols):
            if not usable[last, j]:
                continue
            p_up = float(model.predict_proba(features[last:last + 1, j])[0])
            row = table[int(bucket_of(p_up, cuts))]
            coin = check["coins"].get(symbol)
            sigma = volatility[last, j] * math.sqrt(horizon)
            forecasts[symbol]["horizons"][key] = {
                "p_up": p_up, "bucket": row["index"], "side": row["side"], "status": _status(row, coin),
                "bucket_up_rate": row.get("up_rate"), "bucket_net": row.get("net"), "bucket_t": row.get("t_stat"),
                "bucket_win_rate": row.get("win_rate"),
                "expected_move": float(math.expm1(sigma)) if np.isfinite(sigma) else None,
                "coin_signals": (coin or {}).get("signals"), "coin_net": (coin or {}).get("net"),
            }

        # ---- since training: forecasts the final model made on hours it was not trained on
        first = int(np.searchsorted(panel.ts + HOUR_MS, report["live_from_ms"][key]))
        forward = forward_returns(panel, horizon)
        rows, cols = np.nonzero(usable[first:])
        rows = rows + first
        summary: dict[str, Any] = {"from_ms": report["live_from_ms"][key], "forecasts": int(len(rows)),
                                   "scored": 0, "signals": 0, "pending": 0, "hit_rate": None, "net": None,
                                   "win_rate": None, "auc": None, "recent": []}
        if len(rows):
            p = model.predict_proba(features[rows, cols])
            fwd = forward[rows, cols]
            done = np.isfinite(fwd)
            buckets = bucket_of(p, cuts)
            signal = np.array([table[b]["edge"] for b in buckets])
            sides = np.array([table[b]["side"] for b in buckets])
            summary["scored"] = int(done.sum())
            summary["pending"] = int((signal & ~done).sum())
            if done.sum() >= 50 and len(np.unique(fwd[done] > 0)) == 2:
                summary["auc"] = classification_scores((fwd[done] > 0).astype(np.int32), p[done])["auc"]
            taken = signal & done
            if taken.any():
                net = np.where(sides[taken] == "long", np.expm1(fwd[taken]), -np.expm1(fwd[taken])) - cost
                summary.update(signals=int(taken.sum()), net=float(net.mean()), win_rate=float((net > 0).mean()),
                               hit_rate=float(((fwd[taken] > 0) == (sides[taken] == "long")).mean()))
            for i in np.nonzero(signal)[0][-25:][::-1]:
                outcome = float(math.expm1(fwd[i])) if done[i] else None
                summary["recent"].append({
                    "time_ms": int(panel.ts[rows[i]] + HOUR_MS), "symbol": panel.symbols[cols[i]],
                    "side": str(sides[i]), "p_up": float(p[i]), "move": outcome,
                    "net": None if outcome is None else (outcome if sides[i] == "long" else -outcome) - cost,
                })
        record[key] = summary

    return {"as_of_ms": int(panel.ts[last] + HOUR_MS), "next_update_ms": int(panel.ts[last] + 2 * HOUR_MS),
            "forecasts": list(forecasts.values()), "record": record}
