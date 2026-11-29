"""Backtest orchestration.

One *fold* = an in-sample window used to train the classifiers and pick the thresholds,
followed by an out-of-sample window on which the frozen strategy is evaluated.

* ``run_regime``        the paper's protocol on one market regime (final week out-of-sample)
* ``run_experiment``    several regimes, checkpointed, with results.json + HTML/CSV report
* ``run_walk_forward``  rolling folds over a longer date range
* ``simulate_single``   one coin, one threshold pair
* ``benchmark``         timing of the simulation / training loop

No step ever looks ahead: features are lagged, the thresholds are chosen before the
out-of-sample window starts, and an embargo separates the two windows.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import __version__
from .config import all_symbols, get_regime, split_dates, traded_coins
from .data_loader import DataError, Panel, load_panel
from .metrics import deflated_sharpe_ratio, max_drawdown, pbo_cscv, portfolio_returns, sharpe_ratio, summarize
from .ml_model import BinaryModel, classification_scores
from .preprocessing import LOOKBACK, build_features, log_returns, make_labels, roll_half_spread, valid_rows
from .strategy import (
    ExecutionModel,
    ExitRule,
    Market,
    SimResult,
    build_exec_arrays,
    buy_and_hold,
    delay_signal,
    simulate_barrier,
    simulate_lag,
)
from .utils import (
    MINUTES_PER_YEAR,
    MS_PER_DAY,
    MS_PER_MINUTE,
    LogFn,
    date_to_ms,
    downsample_index,
    ms_to_iso,
    noop_log,
    parse_date,
    read_json,
    reports_dir,
    sha256_bytes,
    utc_now,
    write_json,
)

ProgressFn = Callable[[float, str, str], None]
DISCLAIMER = (
    "Hypothetical backtest results. They do not include every real-world friction, are not "
    "trading advice, and past patterns may not persist."
)
# Share of a window's minutes every symbol must have on file. Minutes that are missing are
# forward-filled into a flat price, so a hole would quietly turn into "no movement, no trades".
MIN_COVERAGE = 0.95
# Settings that do not change the numbers stored in a regime's checkpoints: each control has
# its own checkpoint, the other two blocks are not used by a regime run.
_FINGERPRINT_SKIP = ("controls", "paper_reference", "walk_forward", "desk", "pipeline")


def _noop_progress(_fraction: float, _phase: str, _detail: str) -> None:
    return None


def require_coverage(panel: Panel, what: str) -> None:
    """Refuse to backtest a window in which a symbol has too few of its minutes stored."""
    thin = {sym: q["coverage"] for sym, q in panel.quality.get("symbols", {}).items()
            if q["coverage"] < MIN_COVERAGE}
    if thin:
        detail = ", ".join(f"{sym} has {share:.0%}" for sym, share in thin.items())
        raise DataError(f"incomplete data for {what}: {detail} of the minutes; download the missing days first")


def config_fingerprint(cfg: dict) -> str:
    """Hash of the engine version and of every setting that changes a regime's results."""
    relevant = {k: v for k, v in cfg.items() if k not in _FINGERPRINT_SKIP}
    relevant["model"] = {k: v for k, v in cfg["model"].items() if k != "workers"}
    payload = json.dumps({"engine": __version__, "config": relevant}, sort_keys=True, default=str)
    return sha256_bytes(payload.encode("utf-8"))


def _claim_checkpoints(checkpoint_dir: Path, cfg: dict) -> None:
    """Resuming is only safe with the settings that produced the checkpoints: verify, then record them."""
    marker = checkpoint_dir / "settings.json"
    fingerprint = config_fingerprint(cfg)
    existing = [p for p in checkpoint_dir.glob("*.json") if p.name != marker.name] if checkpoint_dir.exists() else []
    if existing:
        stored = read_json(marker).get("fingerprint") if marker.exists() else None
        if stored != fingerprint:
            raise ValueError(
                f"run '{checkpoint_dir.parent.name}' already holds results computed with different settings "
                "or another engine version; use a new run id, or delete that run, so the two are not mixed")
    write_json(marker, {"fingerprint": fingerprint, "engine_version": __version__})


# --------------------------------------------------------------------------- fold definition
@dataclass
class FoldMasks:
    """Boolean row masks of one fold."""

    is_mask: np.ndarray      # in-sample bars
    oos_mask: np.ndarray     # out-of-sample bars
    fit_mask: np.ndarray     # bars used to train the models that are scored during threshold selection
    select_mask: np.ndarray  # bars on which threshold pairs are compared
    embargo: int

    def describe(self, ts: np.ndarray) -> dict[str, Any]:
        def span(mask: np.ndarray) -> dict[str, Any]:
            idx = np.flatnonzero(mask)
            if len(idx) == 0:
                return {"bars": 0, "start": None, "end": None}
            return {"bars": int(len(idx)), "start": ms_to_iso(ts[idx[0]]), "end": ms_to_iso(ts[idx[-1]])}

        return {"in_sample": span(self.is_mask), "out_of_sample": span(self.oos_mask),
                "selection": span(self.select_mask), "embargo_minutes": self.embargo}


def build_masks(ts: np.ndarray, is_start_ms: int, oos_start_ms: int, end_ms: int, cfg: dict) -> FoldMasks:
    """Split the clock into in-sample / out-of-sample rows with an embargo in between."""
    embargo = max(int(cfg["split"]["embargo_minutes"]), LOOKBACK[cfg["model"]["feature_set"]])
    is_mask = (ts >= is_start_ms) & (ts < oos_start_ms - embargo * MS_PER_MINUTE)
    oos_mask = (ts >= oos_start_ms) & (ts < end_ms)
    if cfg["selection"]["mode"] == "validation":
        idx = np.flatnonzero(is_mask)
        cut = int(len(idx) * (1.0 - float(cfg["selection"]["validation_fraction"])))
        fit_mask = np.zeros_like(is_mask)
        select_mask = np.zeros_like(is_mask)
        fit_mask[idx[: max(cut - embargo, 0)]] = True
        select_mask[idx[cut:]] = True
    else:
        fit_mask, select_mask = is_mask.copy(), is_mask.copy()
    if is_mask.sum() < 500 or oos_mask.sum() < 100:
        raise DataError(
            f"not enough bars for this split (in-sample {int(is_mask.sum())}, out-of-sample {int(oos_mask.sum())})")
    return FoldMasks(is_mask, oos_mask, fit_mask, select_mask, embargo)


# --------------------------------------------------------------------------- per-coin state
@dataclass
class CoinData:
    symbol: str
    market: Market
    returns: np.ndarray
    features: np.ndarray
    feature_names: list[str]
    valid: np.ndarray
    half_spread: float = 0.0


def _variant_setup(cfg: dict, variant: str) -> tuple[str, str]:
    """(leader symbol, feature set) used by a variant."""
    feature_set = {"alt_only": "alt_only", "leader_only": "leader_only"}.get(variant, cfg["model"]["feature_set"])
    leader = "ETH" if variant == "eth_leader" else cfg["leader"]
    return leader, feature_set


def prepare_coins(panel: Panel, cfg: dict, symbols: list[str], masks: FoldMasks,
                  variant: str = "baseline") -> dict[str, CoinData]:
    """Features, returns and market arrays for every coin of a variant."""
    leader, feature_set = _variant_setup(cfg, variant)
    if not panel.has(leader):
        raise DataError(f"leader {leader} is not in the loaded data")
    leader_close = panel.get("close", leader)
    leader_returns = None
    if variant == "shuffled_btc":
        # Circular shift keeps the leader's own dynamics but breaks its alignment with the alts.
        rng = np.random.default_rng(int(cfg["model"]["seed"]) + 101)
        shift = int(rng.integers(panel.n_bars // 4, max(panel.n_bars // 4 + 1, 3 * panel.n_bars // 4)))
        leader_returns = np.roll(np.nan_to_num(log_returns(leader_close)), shift)
        leader_returns[0] = np.nan

    coins: dict[str, CoinData] = {}
    for sym in symbols:
        if sym == leader or not panel.has(sym):
            continue
        market = Market.from_panel(panel, sym)
        returns = log_returns(market.close)
        features, names = build_features(leader_close, market.close, market.trades, feature_set, leader_returns)
        coins[sym] = CoinData(
            symbol=sym, market=market, returns=returns, features=features, feature_names=names,
            valid=valid_rows(features, returns),
            half_spread=roll_half_spread(returns[masks.is_mask]),
        )
    return coins


class FoldRunner:
    """Trains the classifiers of one fold and simulates any threshold pair on any slice."""

    def __init__(self, panel: Panel, cfg: dict, masks: FoldMasks, variant: str = "baseline",
                 symbols: list[str] | None = None, log: LogFn = noop_log):
        self.panel, self.cfg, self.masks, self.variant, self.log = panel, cfg, masks, variant, log
        self.entry_grid = list(cfg["grid"]["entry"])
        self.hold_grid = list(cfg["grid"]["hold"])
        self.coins = prepare_coins(panel, cfg, symbols or traded_coins(cfg), masks, variant)
        self.two_stage = cfg["selection"]["mode"] == "validation"
        # predictions[stage][kind][symbol][threshold] -> int8 array over the whole panel
        self.pred: dict[str, dict[str, dict[str, dict[float, np.ndarray]]]] = {
            "select": {"entry": {}, "hold": {}}, "final": {"entry": {}, "hold": {}}}
        self.models: dict[str, dict[str, dict[float, BinaryModel]]] = {"entry": {}, "hold": {}}
        self.paper = ExecutionModel(name="paper_close", fill="close", fee_rate=float(cfg["fee_rate"]))
        self.fit_seconds = 0.0

    # ------------------------------------------------------------------ training
    def _fit_one(self, coin: CoinData, threshold: float, train_mask: np.ndarray,
                 rng: np.random.Generator | None) -> tuple[BinaryModel, np.ndarray]:
        labels = make_labels(coin.returns, threshold)
        rows = train_mask & coin.valid
        y = labels[rows]
        if rng is not None:  # negative control: labels carry no information
            y = rng.permutation(y)
        model = BinaryModel(self.cfg["model"].get("params"), self.cfg["model"]["seed"],
                            self.cfg["model"].get("num_threads", 1), coin.feature_names)
        model.fit(coin.features[rows], y)
        pred = np.zeros(len(labels), dtype=np.int8)
        pred[coin.valid] = model.predict(coin.features[coin.valid])
        return model, pred

    def _fit_task(self, task: tuple[int, str, str, float]):
        """Train the model(s) of one (coin, kind, threshold) cell; safe to run in a worker thread."""
        index, sym, kind, thr = task
        coin = self.coins[sym]

        def rng(stage: int) -> np.random.Generator | None:
            if self.variant != "random_labels":
                return None  # the seed depends only on the cell, never on scheduling order
            return np.random.default_rng([int(self.cfg["model"]["seed"]), index, stage])

        model, pred = self._fit_one(coin, thr, self.masks.is_mask, rng(0))
        select_pred = self._fit_one(coin, thr, self.masks.fit_mask, rng(1))[1] if self.two_stage else pred
        return sym, kind, thr, model, pred, select_pred

    def fit(self, progress: Callable[[int, int, str], None] | None = None) -> None:
        """Train one entry model per entry threshold and one hold model per hold threshold, per coin.

        Models are independent, so they are trained in a thread pool (LightGBM releases the
        GIL). Each model uses ``model.num_threads`` threads; ``model.workers`` models run at
        once. Keep ``workers x num_threads`` at or below the number of CPU cores.
        """
        started = time.perf_counter()
        tasks = []
        for sym in self.coins:
            for kind, grid in (("entry", self.entry_grid), ("hold", self.hold_grid)):
                self.models[kind][sym] = {}
                self.pred["final"][kind][sym] = {}
                self.pred["select"][kind][sym] = {}
                for thr in grid:
                    tasks.append((len(tasks), sym, kind, thr))
        workers = max(1, min(int(self.cfg["model"].get("workers", 1)), len(tasks)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for done, (sym, kind, thr, model, pred, select_pred) in enumerate(pool.map(self._fit_task, tasks), 1):
                self.models[kind][sym][thr] = model
                self.pred["final"][kind][sym][thr] = pred
                self.pred["select"][kind][sym][thr] = select_pred
                if progress:
                    progress(done, len(tasks), sym)
        self.fit_seconds = time.perf_counter() - started

    # ------------------------------------------------------------------ simulation
    def execution(self, spec: dict | ExecutionModel, sym: str) -> ExecutionModel:
        """Execution model for a coin; ``half_spread: roll`` resolves to its in-sample estimate."""
        if isinstance(spec, ExecutionModel):
            return spec
        return ExecutionModel.from_dict(spec, float(self.cfg["fee_rate"]), self.coins[sym].half_spread)

    def sim(self, sym: str, entry: float, hold: float, mask: np.ndarray,
            spec: dict | ExecutionModel | None = None, stage: str = "final") -> SimResult:
        """The lag strategy for one coin and one threshold pair on the rows of ``mask``."""
        coin = self.coins[sym]
        execution = self.execution(spec or self.paper, sym)
        arrays = build_exec_arrays(coin.market, execution).subset(mask)
        entry_sig = delay_signal(self.pred[stage]["entry"][sym][entry], execution.delay_bars)[mask]
        hold_sig = delay_signal(self.pred[stage]["hold"][sym][hold], execution.delay_bars)[mask]
        return simulate_lag(entry_sig, hold_sig, arrays)

    def sim_exit(self, sym: str, entry: float, hold: float, mask: np.ndarray, rule: ExitRule,
                 spec: dict | ExecutionModel | None = None) -> SimResult:
        """Same entry model, but the position is closed by ``rule``."""
        if rule.type == "model":
            return self.sim(sym, entry, hold, mask, spec)
        coin = self.coins[sym]
        execution = self.execution(spec or self.paper, sym)
        arrays = build_exec_arrays(coin.market, execution).subset(mask)
        entry_sig = delay_signal(self.pred["final"]["entry"][sym][entry], execution.delay_bars)[mask]
        return simulate_barrier(entry_sig, coin.market, arrays, rule, mask)

    def bh(self, sym: str, mask: np.ndarray) -> SimResult:
        arrays = build_exec_arrays(self.coins[sym].market, self.paper).subset(mask)
        return buy_and_hold(arrays.r_hold, float(self.cfg["fee_rate"]))

    def grid(self, symbols: list[str], mask: np.ndarray, spec: dict | ExecutionModel | None = None,
             stage: str = "select") -> tuple[list[dict], dict]:
        """Eq. (11): mean cumulative return over ``symbols`` for every threshold pair; returns (table, best)."""
        table = []
        for entry in self.entry_grid:
            for hold in self.hold_grid:
                returns = {s: self.sim(s, entry, hold, mask, spec, stage).total_return for s in symbols}
                table.append({"entry": entry, "hold": hold,
                              "mean_return": float(np.mean(list(returns.values()))), "returns": returns})
        best = max(table, key=lambda row: row["mean_return"])  # first maximum in grid order
        return table, {"entry": best["entry"], "hold": best["hold"], "mean_return": best["mean_return"]}


# --------------------------------------------------------------------------- helpers
def _portfolio_metrics(sims: list[SimResult]) -> dict[str, Any]:
    port = portfolio_returns(sims)
    lr = np.log1p(port)
    return {
        "total_return": float(np.expm1(lr.sum())) if len(lr) else 0.0,
        "sharpe": sharpe_ratio(lr, MINUTES_PER_YEAR),
        "max_drawdown": max_drawdown(lr),
        "n_trades": int(sum(s.n_trades for s in sims)),
        "exposure": float(np.mean([s.exposure.mean() for s in sims])) if sims else 0.0,
    }


def _curve(lr: np.ndarray, idx: np.ndarray) -> list[float]:
    """Cumulative return in percent, sampled at ``idx``."""
    return (np.expm1(np.cumsum(lr))[idx] * 100.0).round(3).tolist()


def _mean(values: list[float | None]) -> float | None:
    clean = [v for v in values if v is not None and np.isfinite(v)]
    return float(np.mean(clean)) if clean else None


def _model_scores(runner: FoldRunner, sym: str, entry: float, hold: float) -> dict[str, Any]:
    coin = runner.coins[sym]
    rows = runner.masks.oos_mask & coin.valid
    out = {}
    for kind, thr in (("entry", entry), ("hold", hold)):
        model = runner.models[kind][sym][thr]
        proba = model.predict_proba(coin.features[rows])
        out[kind] = {**classification_scores(make_labels(coin.returns, thr)[rows], proba),
                     "threshold": thr, "n_train": model.n_train, "train_positive_rate": model.positive_rate,
                     "importance": model.importance()}
    return out


_SCALAR_SCORES = ("n", "accuracy", "precision", "base_rate", "predicted_rate", "auc")


def _scalar_scores(scores: dict[str, Any]) -> dict[str, Any]:
    """Model scores without the per-bin and per-input detail, for variants that are only compared."""
    return {sym: {kind: {key: values[key] for key in _SCALAR_SCORES} for kind, values in by_kind.items()}
            for sym, by_kind in scores.items()}


def _save_models(runner: FoldRunner, entry: float, hold: float, models_dir: Path, meta: dict) -> list[dict]:
    saved = []
    for sym, coin in runner.coins.items():
        payload = {
            **meta, "symbol": sym, "features": coin.feature_names,
            "entry_threshold": entry, "hold_threshold": hold,
            "entry": runner.models["entry"][sym][entry].to_dict(),
            "hold": runner.models["hold"][sym][hold].to_dict(),
        }
        path = models_dir / f"{sym}.json"
        write_json(path, payload)
        saved.append({"symbol": sym, "file": path.name})
    return saved


def _realistic_spec(cfg: dict) -> dict | None:
    """The execution scenario the config names as "realistic", if it exists."""
    name = cfg.get("realistic_scenario")
    return next((s for s in cfg.get("execution_scenarios") or [] if s["name"] == name), None)


# --------------------------------------------------------------------------- one variant of one fold
def run_variant(
    panel: Panel,
    cfg: dict,
    masks: FoldMasks,
    variant: str = "baseline",
    *,
    full: bool = True,
    with_realistic: bool = False,
    log: LogFn = noop_log,
    progress: ProgressFn = _noop_progress,
    models_dir: Path | None = None,
    model_meta: dict | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Train, select thresholds in-sample and evaluate out-of-sample.

    Returns ``(summary, arrays)``. ``summary`` is JSON-ready. ``arrays`` keeps the raw
    out-of-sample series (per-coin log returns, the configuration return matrix) for callers
    that aggregate several folds.
    """
    small_caps = list(cfg["universe"]["small_caps"])
    references = list(cfg["universe"]["references"]) if full else []
    runner = FoldRunner(panel, cfg, masks, variant, small_caps + references, log)
    small = [s for s in small_caps if s in runner.coins]
    refs = [s for s in references if s in runner.coins]
    if not small:
        raise DataError(f"variant {variant}: none of the small-cap coins has data")

    leader, feature_set = _variant_setup(cfg, variant)
    runner.fit(lambda i, n, sym: progress(0.6 * i / n, "training", f"{variant}: {sym} ({i}/{n})"))
    log(f"{variant}: trained {len(runner.coins) * (len(runner.entry_grid) + len(runner.hold_grid))} models "
        f"in {runner.fit_seconds:.1f}s")

    # ---- threshold selection on the in-sample (or validation) slice, paper execution
    table, best = runner.grid(small, masks.select_mask)
    entry, hold = best["entry"], best["hold"]
    progress(0.7, "selecting thresholds", variant)

    oos = masks.oos_mask
    lag = {s: runner.sim(s, entry, hold, oos) for s in small + refs}
    bh = {s: runner.bh(s, oos) for s in small + refs}
    summary: dict[str, Any] = {
        "variant": variant, "leader": leader, "feature_set": feature_set,
        "features": runner.coins[small[0]].feature_names,
        "selection_mode": cfg["selection"]["mode"],
        "best": best,
        "mean_is_return": best["mean_return"],
        "mean_oos_return": float(np.mean([lag[s].total_return for s in small])),
        "mean_bh_return": float(np.mean([bh[s].total_return for s in small])),
        "oos_returns": {s: lag[s].total_return for s in small + refs},
        "oos_trades": {s: lag[s].n_trades for s in small + refs},
        "fit_seconds": round(runner.fit_seconds, 2),
    }
    arrays: dict[str, Any] = {
        "ts": panel.ts[oos], "lag": {s: lag[s] for s in small + refs}, "bh": bh,
        "small": small, "refs": refs, "best": best,
    }

    # ---- every configuration out-of-sample: needed for DSR / PBO and shown for transparency
    matrix = np.empty((int(oos.sum()), len(table)))
    oos_grid = []
    for k, row in enumerate(table):
        sims = [runner.sim(s, row["entry"], row["hold"], oos) for s in small]
        matrix[:, k] = portfolio_returns(sims)
        oos_grid.append({"entry": row["entry"], "hold": row["hold"],
                         "mean_return": float(np.mean([s.total_return for s in sims])),
                         "sharpe": sharpe_ratio(matrix[:, k], MINUTES_PER_YEAR)})
    arrays["matrix"] = matrix
    chosen = next(i for i, row in enumerate(table) if row["entry"] == entry and row["hold"] == hold)
    trial_sharpes = np.array([sharpe_ratio(matrix[:, k]) for k in range(matrix.shape[1])])
    summary["grid"] = table
    summary["oos_grid"] = oos_grid
    summary["dsr"] = deflated_sharpe_ratio(matrix[:, chosen], trial_sharpes)
    summary["pbo"] = pbo_cscv(matrix, int(cfg["validation"]["pbo_blocks"]))
    ranked = sorted(oos_grid, key=lambda r: r["mean_return"], reverse=True)
    summary["oos_rank_of_selected"] = 1 + next(
        i for i, r in enumerate(ranked) if r["entry"] == entry and r["hold"] == hold)

    if with_realistic:
        # Same models, thresholds re-chosen in-sample under the realistic execution scenario.
        spec = _realistic_spec(cfg)
        if spec is not None:
            _, re_best = runner.grid(small, masks.select_mask, spec)
            realistic = {s: runner.sim(s, re_best["entry"], re_best["hold"], oos, spec) for s in small}
            arrays["realistic"] = realistic
            summary["realistic"] = {
                "scenario": spec["name"], "entry": re_best["entry"], "hold": re_best["hold"],
                "mean_return": float(np.mean([realistic[s].total_return for s in small])),
            }

    # ---- what the two classifiers of each coin know about the out-of-sample bars
    scores = {s: _model_scores(runner, s, entry, hold) for s in small + refs}
    if not full:
        summary["model"] = scores
        return summary, arrays

    # ---- per-coin detail
    coins_out: dict[str, Any] = {}
    for s in small + refs:
        coin = runner.coins[s]
        coins_out[s] = {
            "group": "small_cap" if s in small else "reference",
            "lag": summarize(lag[s]),
            "bh": summarize(bh[s]),
            "is_lag_return": runner.sim(s, entry, hold, masks.select_mask, stage="select").total_return,
            "is_bh_return": runner.bh(s, masks.is_mask).total_return,
            "model": scores[s],
            "roll_half_spread_bps": coin.half_spread * 1e4,
            "oos_zero_trade_pct": float((coin.market.trades[oos] == 0).mean() * 100),
        }
    summary["coins"] = coins_out
    leader_market = Market.from_panel(panel, leader)
    leader_bh = buy_and_hold(build_exec_arrays(leader_market, runner.paper).subset(oos).r_hold,
                             float(cfg["fee_rate"]))
    summary["portfolio"] = {
        "lag": _portfolio_metrics([lag[s] for s in small]),
        "bh": _portfolio_metrics([bh[s] for s in small]),
        "leader_bh_return": leader_bh.total_return,
    }

    idx = downsample_index(int(oos.sum()), 300)
    summary["equity"] = {
        "ts": panel.ts[oos][idx].tolist(),
        "series": {s: {"lag": _curve(lag[s].lr, idx), "bh": _curve(bh[s].lr, idx)} for s in small + refs},
        "portfolio": {
            "lag": _curve(np.log1p(portfolio_returns([lag[s] for s in small])), idx),
            "bh": _curve(np.log1p(portfolio_returns([bh[s] for s in small])), idx),
        },
        "leader_bh": _curve(leader_bh.lr, idx),
    }

    # ---- execution scenarios: how much of the result survives realistic fills?
    realistic_name = cfg.get("realistic_scenario")
    realistic_spec = _realistic_spec(cfg)
    scenarios = []
    for spec in cfg.get("execution_scenarios") or []:
        same = {s: runner.sim(s, entry, hold, oos, spec) for s in small + refs}
        _, re_best = runner.grid(small, masks.select_mask, spec)
        redo = {s: runner.sim(s, re_best["entry"], re_best["hold"], oos, spec) for s in small + refs}
        if realistic_spec is not None and spec["name"] == realistic_spec["name"]:
            # the same account as the headline "realistic" number, drawn next to the paper one
            for s in small + refs:
                summary["equity"]["series"][s]["realistic"] = _curve(redo[s].lr, idx)
            summary["equity"]["portfolio"]["realistic"] = _curve(
                np.log1p(portfolio_returns([redo[s] for s in small])), idx)
        scenarios.append({
            "name": spec["name"], "spec": spec,
            "half_spread_bps": {s: runner.execution(spec, s).half_spread * 1e4 for s in small + refs},
            "same_thresholds": {
                "mean_return": float(np.mean([same[s].total_return for s in small])),
                "returns": {s: same[s].total_return for s in small + refs},
                "trades": {s: same[s].n_trades for s in small + refs},
            },
            "reoptimized": {
                "entry": re_best["entry"], "hold": re_best["hold"],
                "mean_is_return": re_best["mean_return"],
                "mean_return": float(np.mean([redo[s].total_return for s in small])),
                "returns": {s: redo[s].total_return for s in small + refs},
                "trades": {s: redo[s].n_trades for s in small + refs},
            },
        })
    summary["execution"] = scenarios
    progress(0.85, "execution scenarios", variant)

    # ---- exit rules: is the hold model worth its complexity?
    exits = []
    for spec in cfg.get("exits") or []:
        rule = ExitRule.from_dict(spec)
        row: dict[str, Any] = {"name": rule.name, "spec": spec}
        for label, exec_spec in (("paper", None), ("realistic", realistic_spec)):
            if label == "realistic" and realistic_spec is None:
                continue
            stats = [summarize(runner.sim_exit(s, entry, hold, oos, rule, exec_spec)) for s in small]
            row[label] = {
                "mean_return": float(np.mean([m["total_return"] for m in stats])),
                "mean_trades": float(np.mean([m["n_trades"] for m in stats])),
                "hit_rate": _mean([m["hit_rate"] for m in stats]),
                "avg_duration_bars": _mean([m["avg_duration_bars"] for m in stats]),
                "max_drawdown": float(np.mean([m["max_drawdown"] for m in stats])),
                "returns": {s: m["total_return"] for s, m in zip(small, stats)},
            }
        exits.append(row)
    summary["exits"] = exits
    summary["realistic_scenario"] = realistic_name if realistic_spec else None

    if models_dir is not None:
        summary["models"] = _save_models(runner, entry, hold, models_dir, {
            **(model_meta or {}), "leader": leader, "feature_set": feature_set,
            "fee_rate": float(cfg["fee_rate"]), "quote": cfg.get("quote", "USDT"),
        })
    progress(1.0, "done", variant)
    return summary, arrays


# --------------------------------------------------------------------------- one regime
def run_regime(
    cfg: dict,
    regime: dict,
    *,
    store: Path | None = None,
    log: LogFn = noop_log,
    progress: ProgressFn = _noop_progress,
    checkpoint_dir: Path | None = None,
    models_dir: Path | None = None,
) -> dict[str, Any]:
    """Baseline replication plus controls for one market regime."""
    name = regime["name"]
    is_start, oos_start, end = split_dates(regime, int(cfg["split"]["oos_days"]))
    panel = load_panel(all_symbols(cfg), is_start, end, store=store)
    require_coverage(panel, f"regime {name}")
    masks = build_masks(panel.ts, date_to_ms(is_start), date_to_ms(oos_start), date_to_ms(end) + MS_PER_DAY, cfg)
    controls = [c for c in cfg.get("controls") or []]
    units = 1.0 + 0.45 * len(controls)  # a control is cheaper than the baseline

    def checkpoint(key: str) -> Path | None:
        return checkpoint_dir / f"{name}__{key}.json" if checkpoint_dir else None

    result: dict[str, Any] = {
        "regime": {"name": name, "label": regime["label"], "start": regime["start"].isoformat(),
                   "end": regime["end"].isoformat(), "oos_start": oos_start.isoformat()},
        "split": masks.describe(panel.ts),
        "quality": panel.quality,
        "paper": {
            "thresholds": (cfg.get("paper_reference", {}).get("thresholds") or {}).get(name),
            "returns_pct": (cfg.get("paper_reference", {}).get("returns_pct") or {}).get(name),
        },
        "controls": {},
    }

    path = checkpoint("baseline")
    if path and path.exists():
        result["baseline"] = read_json(path)
        log(f"{name}: baseline restored from checkpoint")
    else:
        log(f"{name}: baseline - {masks.is_mask.sum():,} in-sample bars, {masks.oos_mask.sum():,} out-of-sample bars")
        baseline, _ = run_variant(
            panel, cfg, masks, "baseline", full=True, log=lambda m: log(f"{name}: {m}"),
            progress=lambda f, phase, detail: progress(f / units, phase, f"{name} {detail}"),
            models_dir=(models_dir / name) if models_dir else None,
            model_meta={"regime": name, "trained_from": masks.describe(panel.ts)["in_sample"]["start"],
                        "trained_to": masks.describe(panel.ts)["in_sample"]["end"]},
        )
        result["baseline"] = baseline
        if path:
            write_json(path, baseline)
    best = result["baseline"]["best"]
    log(f"{name}: thresholds entry={best['entry']:+.4f} hold={best['hold']:+.4f} | "
        f"out-of-sample mean lag {result['baseline']['mean_oos_return']:+.1%} "
        f"vs buy-and-hold {result['baseline']['mean_bh_return']:+.1%}")

    for i, control in enumerate(controls):
        path = checkpoint(f"control__{control}")
        if path and path.exists():
            result["controls"][control] = read_json(path)
            continue
        base = (1.0 + 0.45 * i) / units
        try:
            summary, _ = run_variant(
                panel, cfg, masks, control, full=False, log=lambda m: log(f"{name}: {m}"),
                progress=lambda f, phase, detail, b=base: progress(b + 0.45 * f / units, phase, f"{name} {detail}"),
            )
            keep = ("variant", "leader", "feature_set", "features", "best", "mean_is_return", "mean_oos_return",
                    "mean_bh_return", "oos_returns", "oos_trades", "dsr", "pbo", "fit_seconds")
            summary = {**{k: summary[k] for k in keep}, "model": _scalar_scores(summary["model"])}
        except DataError as exc:
            summary = {"variant": control, "skipped": str(exc)}
            log(f"{name}: control {control} skipped - {exc}")
        result["controls"][control] = summary
        if path:
            write_json(path, summary)
        if "skipped" not in summary:
            log(f"{name}: control {control} -> out-of-sample mean {summary['mean_oos_return']:+.1%}")
    result["assessment"] = assess_regime(result, cfg)
    progress(1.0, "done", name)
    return result


def assess_regime(result: dict[str, Any], cfg: dict) -> dict[str, Any]:
    """Plain-language reading of one regime's numbers.

    ``status`` is one of
      ``survives``    beats buy-and-hold with realistic fills and passes the overfitting checks
      ``paper_only``  beats buy-and-hold only under the paper's fill assumption
      ``no_edge``     does not beat buy-and-hold even under the paper's assumptions
    """
    base = result["baseline"]
    lag, bh = base["mean_oos_return"], base["mean_bh_return"]
    scenarios = {s["name"]: s for s in base.get("execution") or []}
    realistic_name = base.get("realistic_scenario")
    realistic = scenarios.get(realistic_name) if realistic_name else None
    realistic_return = realistic["reoptimized"]["mean_return"] if realistic else None
    dsr, pbo = base["dsr"].get("dsr"), base["pbo"].get("pbo")
    dsr_flag = float(cfg["validation"]["dsr_flag_below"])
    hurdle = max(bh, 0.0)

    points = [{
        "kind": "good" if lag > hurdle else "bad",
        "text": (f"Under the paper's assumptions (fill at the close that produced the signal, "
                 f"{cfg['fee_rate']:.2%} fee) the lag strategy returned {lag:+.1%} out-of-sample, averaged over "
                 f"the small caps, against {bh:+.1%} for buy-and-hold."),
    }]
    if realistic_return is not None:
        points.append({
            "kind": "good" if realistic_return > hurdle else "bad",
            "text": (f"Filling at the next bar's open and paying the estimated half-spread "
                     f"('{realistic_name}', thresholds re-optimised for it) changes that to {realistic_return:+.1%}."),
        })
    if dsr is not None:
        ok = dsr >= dsr_flag
        points.append({
            "kind": "good" if ok else "warn",
            "text": (f"Deflated Sharpe Ratio {dsr:.2f} after {base['dsr']['n_trials']} configurations tried: "
                     + ("the result is not explained by picking the luckiest configuration."
                        if ok else f"below the {dsr_flag:.2f} flag, so it may be the luckiest of the configurations.")),
        })
    if pbo is not None:
        ok = pbo <= 0.5
        points.append({
            "kind": "good" if ok else "warn",
            "text": (f"Probability of backtest overfitting {pbo:.0%}: the pair that looks best on one part of the "
                     "out-of-sample week " + ("also ranks in the top half on the rest."
                                              if ok else "tends to rank in the bottom half on the rest.")),
        })
    controls = result.get("controls") or {}
    shuffled = controls.get("shuffled_btc", {}).get("mean_oos_return")
    if shuffled is not None:
        points.append({
            "kind": "info",
            "text": (f"With {cfg['leader']}'s returns shifted in time (no real lead-lag link) the same procedure "
                     f"returns {shuffled:+.1%}; the gap to {lag:+.1%} is what the {cfg['leader']} signal adds."),
        })
    random_labels = controls.get("random_labels", {}).get("mean_oos_return")
    if random_labels is not None:
        points.append({"kind": "info",
                       "text": f"Trained on shuffled labels (no information) it returns {random_labels:+.1%}."})

    passes_checks = (dsr is None or dsr >= dsr_flag) and (pbo is None or pbo <= 0.5)
    if lag <= hurdle:
        status, headline = "no_edge", "No edge over buy-and-hold, even under the paper's assumptions"
    elif realistic_return is not None and realistic_return > hurdle and passes_checks:
        status, headline = "survives", "The edge survives realistic fills and the overfitting checks"
    elif realistic_return is None and passes_checks:
        status, headline = "paper_only", "Beats buy-and-hold under the paper's assumptions; realistic fills not tested"
    else:
        status, headline = "paper_only", "The edge exists only under the paper's fill assumption"
    return {"status": status, "headline": headline, "points": points,
            "paper_return": lag, "bh_return": bh, "realistic_return": realistic_return,
            "realistic_scenario": realistic_name, "dsr": dsr, "pbo": pbo}


def assess_walk_forward(wf: dict[str, Any], cfg: dict) -> dict[str, Any]:
    """Plain-language reading of a walk-forward run (same statuses as ``assess_regime``)."""
    lag, bh, realistic = wf["mean_oos_return"], wf["mean_bh_return"], wf.get("mean_realistic_return")
    dsr, pbo = wf["dsr"].get("dsr"), wf["pbo"].get("pbo")
    dsr_flag = float(cfg["validation"]["dsr_flag_below"])
    hurdle = max(bh, 0.0)
    n = len(wf["folds"])
    points = [{
        "kind": "good" if lag > hurdle else "bad",
        "text": (f"Under the paper's fill assumption the stitched out-of-sample return over {n} test periods is "
                 f"{lag:+.1%} (mean of the small caps), against {bh:+.1%} for buy-and-hold; "
                 f"{wf['positive_folds']} of {n} periods were profitable."),
    }]
    if realistic is not None:
        points.append({
            "kind": "good" if realistic > hurdle else "bad",
            "text": (f"Filling at the next bar's open and paying the estimated half-spread "
                     f"('{wf['realistic_scenario']}') changes that to {realistic:+.1%}; "
                     f"{wf['positive_folds_realistic']} of {n} periods were profitable."),
        })
    if dsr is not None:
        points.append({"kind": "good" if dsr >= dsr_flag else "warn",
                       "text": f"Deflated Sharpe Ratio {dsr:.2f} ({wf['dsr']['n_trials']} configurations)."})
    if pbo is not None:
        points.append({"kind": "good" if pbo <= 0.5 else "warn",
                       "text": f"Probability of backtest overfitting {pbo:.0%}."})
    passes_checks = (dsr is None or dsr >= dsr_flag) and (pbo is None or pbo <= 0.5)
    if lag <= hurdle:
        status, headline = "no_edge", "No edge over buy-and-hold, even under the paper's assumptions"
    elif realistic is not None and realistic > hurdle and passes_checks:
        status, headline = "survives", "The edge survives realistic fills and the overfitting checks"
    else:
        status, headline = "paper_only", "The edge exists only under the paper's fill assumption"
    return {"status": status, "headline": headline, "points": points, "paper_return": lag, "bh_return": bh,
            "realistic_return": realistic, "realistic_scenario": wf.get("realistic_scenario"),
            "dsr": dsr, "pbo": pbo}


# --------------------------------------------------------------------------- experiments
def new_run_id(tag: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in tag)[:40].strip("-") or "run"
    return f"{utc_now().strftime('%Y%m%d-%H%M%S')}-{safe}"


def run_experiment(
    cfg: dict,
    regime_names: list[str],
    *,
    run_id: str | None = None,
    out_root: Path | None = None,
    store: Path | None = None,
    log: LogFn = noop_log,
    progress: ProgressFn = _noop_progress,
    write_report: bool = True,
) -> dict[str, Any]:
    """Run the full protocol on several regimes and write ``results.json`` (+ report).

    Passing the ``run_id`` of an interrupted run resumes it: finished regimes / controls
    are read back from its checkpoints instead of being recomputed.
    """
    if not regime_names:
        raise ValueError("no regime selected")
    regimes = [get_regime(cfg, n) for n in regime_names]
    run_id = run_id or new_run_id("-".join(regime_names))
    run_dir = (out_root or reports_dir()) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    _claim_checkpoints(run_dir / "checkpoints", cfg)
    started = time.perf_counter()
    results: dict[str, Any] = {
        "run_id": run_id, "mode": "regimes", "engine_version": __version__,
        "created_at": utc_now().isoformat(timespec="seconds"),
        "config": cfg, "regimes": {}, "disclaimer": DISCLAIMER,
    }
    for i, regime in enumerate(regimes):
        log(f"=== regime {regime['name']} ({regime['start']} to {regime['end']}) ===")
        results["regimes"][regime["name"]] = run_regime(
            cfg, regime, store=store, log=log,
            progress=lambda f, phase, detail, i=i: progress((i + f) / len(regimes), phase, detail),
            checkpoint_dir=run_dir / "checkpoints", models_dir=run_dir / "models",
        )
    results["elapsed_seconds"] = round(time.perf_counter() - started, 1)
    results["finished_at"] = utc_now().isoformat(timespec="seconds")
    write_json(run_dir / "results.json", results)
    if write_report:
        from .report import write_reports

        results["files"] = write_reports(results, run_dir)
        write_json(run_dir / "results.json", results)
    log(f"run {run_id} finished in {results['elapsed_seconds']}s -> {run_dir}")
    return results


def run_walk_forward(
    cfg: dict,
    start: Any,
    end: Any,
    *,
    run_id: str | None = None,
    out_root: Path | None = None,
    store: Path | None = None,
    log: LogFn = noop_log,
    progress: ProgressFn = _noop_progress,
    write_report: bool = True,
) -> dict[str, Any]:
    """Rolling in-sample / out-of-sample folds over [start, end]; out-of-sample results are stitched."""
    start_d, end_d = parse_date(start), parse_date(end)
    wf = cfg["walk_forward"]
    train, test, step = int(wf["train_days"]), int(wf["test_days"]), int(wf["step_days"])
    panel = load_panel(all_symbols(cfg), start_d, end_d, store=store)
    require_coverage(panel, f"{start_d} to {end_d}")
    end_ms = date_to_ms(end_d) + MS_PER_DAY

    windows = []
    cursor = start_d
    while date_to_ms(cursor + timedelta(days=train + test)) <= end_ms:
        windows.append((cursor, cursor + timedelta(days=train), cursor + timedelta(days=train + test)))
        cursor += timedelta(days=step)
    if not windows:
        raise DataError(f"the range {start_d} to {end_d} is shorter than one fold ({train + test} days)")

    run_id = run_id or new_run_id(f"walkforward-{start_d}-{end_d}")
    run_dir = (out_root or reports_dir()) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    folds, stitched_lag, stitched_bh, stitched_real, matrices, ts_parts = [], {}, {}, {}, [], []
    for k, (is_start, oos_start, oos_end) in enumerate(windows):
        masks = build_masks(panel.ts, date_to_ms(is_start), date_to_ms(oos_start), date_to_ms(oos_end), cfg)
        summary, arrays = run_variant(
            panel, cfg, masks, "baseline", full=False, with_realistic=True, log=log,
            progress=lambda f, phase, detail, k=k: progress((k + f) / len(windows), phase, f"fold {k + 1} {detail}"),
        )
        folds.append({
            "index": k + 1, "is_start": is_start.isoformat(), "oos_start": oos_start.isoformat(),
            "oos_end": (oos_end - timedelta(days=1)).isoformat(), "best": summary["best"],
            "mean_is_return": summary["mean_is_return"], "mean_oos_return": summary["mean_oos_return"],
            "mean_bh_return": summary["mean_bh_return"], "oos_returns": summary["oos_returns"],
            "oos_rank_of_selected": summary["oos_rank_of_selected"],
            "realistic": summary.get("realistic"),
            "mean_realistic_return": (summary.get("realistic") or {}).get("mean_return"),
            "model": summary["model"],
        })
        for sym in arrays["small"]:
            stitched_lag.setdefault(sym, []).append(arrays["lag"][sym])
            stitched_bh.setdefault(sym, []).append(arrays["bh"][sym])
            if "realistic" in arrays:
                stitched_real.setdefault(sym, []).append(arrays["realistic"][sym])
        matrices.append(arrays["matrix"])
        ts_parts.append(arrays["ts"])
        log(f"fold {k + 1}/{len(windows)}: out-of-sample {oos_start} -> mean lag {summary['mean_oos_return']:+.1%} "
            f"(thresholds {summary['best']['entry']:+.4f} / {summary['best']['hold']:+.4f})")

    def stitch(parts: list[SimResult]) -> SimResult:
        return SimResult(*(np.concatenate([getattr(p, f) for p in parts])
                           for f in ("lr", "exposure", "turnover", "entries", "exits")))

    lag = {s: stitch(p) for s, p in stitched_lag.items()}
    bh = {s: stitch(p) for s, p in stitched_bh.items()}
    real = {s: stitch(p) for s, p in stitched_real.items()}
    matrix = np.vstack(matrices)
    ts = np.concatenate(ts_parts)
    symbols = list(lag)
    port = portfolio_returns([lag[s] for s in symbols])
    # Each fold picks its own best pair, so the stitched track is one more "configuration".
    trial_sharpes = np.array([sharpe_ratio(matrix[:, k]) for k in range(matrix.shape[1])] + [sharpe_ratio(port)])
    idx = downsample_index(len(ts), 400)
    wf_result = {
        "start": start_d.isoformat(), "end": end_d.isoformat(), "train_days": train, "test_days": test,
        "step_days": step, "folds": folds,
        "coins": {s: {"lag": summarize(lag[s]), "bh": summarize(bh[s]),
                      **({"realistic": summarize(real[s])} if real else {})} for s in symbols},
        "portfolio": {"lag": _portfolio_metrics([lag[s] for s in symbols]),
                      "bh": _portfolio_metrics([bh[s] for s in symbols]),
                      **({"realistic": _portfolio_metrics([real[s] for s in symbols])} if real else {})},
        "mean_oos_return": float(np.mean([lag[s].total_return for s in symbols])),
        "mean_bh_return": float(np.mean([bh[s].total_return for s in symbols])),
        "mean_realistic_return": float(np.mean([real[s].total_return for s in symbols])) if real else None,
        "realistic_scenario": (_realistic_spec(cfg) or {}).get("name") if real else None,
        "positive_folds": int(sum(f["mean_oos_return"] > 0 for f in folds)),
        "positive_folds_realistic": (int(sum((f["mean_realistic_return"] or 0) > 0 for f in folds))
                                     if real else None),
        "dsr": deflated_sharpe_ratio(port, trial_sharpes),
        "pbo": pbo_cscv(matrix, int(cfg["validation"]["pbo_blocks"])),
        "equity": {
            "ts": ts[idx].tolist(),
            "series": {s: {"lag": _curve(lag[s].lr, idx), "bh": _curve(bh[s].lr, idx)} for s in symbols},
            "portfolio": {"lag": _curve(np.log1p(port), idx),
                          "bh": _curve(np.log1p(portfolio_returns([bh[s] for s in symbols])), idx),
                          **({"realistic": _curve(np.log1p(portfolio_returns([real[s] for s in symbols])), idx)}
                             if real else {})},
        },
        "quality": panel.quality,
    }
    wf_result["assessment"] = assess_walk_forward(wf_result, cfg)
    results = {
        "run_id": run_id, "mode": "walk_forward", "engine_version": __version__,
        "created_at": utc_now().isoformat(timespec="seconds"), "config": cfg, "regimes": {},
        "walk_forward": wf_result, "disclaimer": DISCLAIMER,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
        "finished_at": utc_now().isoformat(timespec="seconds"),
    }
    write_json(run_dir / "results.json", results)
    if write_report:
        from .report import write_reports

        results["files"] = write_reports(results, run_dir)
        write_json(run_dir / "results.json", results)
    log(f"walk-forward {run_id} finished in {results['elapsed_seconds']}s -> {run_dir}")
    return results


# --------------------------------------------------------------------------- single simulation / benchmark
def simulate_single(cfg: dict, regime: dict, symbol: str, entry: float, hold: float,
                    execution: str = "paper_close", *, store: Path | None = None) -> dict[str, Any]:
    """Train on the in-sample window and report one coin / one threshold pair out-of-sample."""
    cfg = {**cfg, "grid": {"entry": [float(entry)], "hold": [float(hold)]},
           "universe": {"small_caps": [symbol], "references": []}}
    spec = next((s for s in cfg.get("execution_scenarios") or [] if s["name"] == execution), None)
    if spec is None:
        raise ValueError(f"unknown execution scenario '{execution}'")
    is_start, oos_start, end = split_dates(regime, int(cfg["split"]["oos_days"]))
    panel = load_panel([cfg["leader"], symbol], is_start, end, store=store)
    require_coverage(panel, f"regime {regime['name']}")
    masks = build_masks(panel.ts, date_to_ms(is_start), date_to_ms(oos_start), date_to_ms(end) + MS_PER_DAY, cfg)
    runner = FoldRunner(panel, cfg, masks, "baseline", [symbol])
    runner.fit()
    out: dict[str, Any] = {"symbol": symbol, "entry": float(entry), "hold": float(hold),
                           "execution": execution, "regime": regime["name"], "split": masks.describe(panel.ts)}
    for label, mask in (("in_sample", masks.is_mask), ("out_of_sample", masks.oos_mask)):
        out[label] = {"lag": summarize(runner.sim(symbol, float(entry), float(hold), mask, spec)),
                      "bh": summarize(runner.bh(symbol, mask))}
    out["model"] = _model_scores(runner, symbol, float(entry), float(hold))
    return out


def benchmark(cfg: dict, regime: dict, n_configs: int = 100, *, store: Path | None = None,
              seed: int = 0) -> dict[str, Any]:
    """Time model training and simulation so larger sweeps can be sized."""
    rng = np.random.default_rng(seed)
    side = max(2, int(np.ceil(np.sqrt(n_configs))))
    bench_cfg = {**cfg, "grid": {
        "entry": sorted(set(np.round(rng.uniform(-0.0005, 0.001, side), 6).tolist())),
        "hold": sorted(set(np.round(rng.uniform(-0.001, 0.0005, side), 6).tolist())),
    }}
    is_start, oos_start, end = split_dates(regime, int(cfg["split"]["oos_days"]))
    t0 = time.perf_counter()
    panel = load_panel(all_symbols(cfg), is_start, end, store=store)
    load_s = time.perf_counter() - t0
    masks = build_masks(panel.ts, date_to_ms(is_start), date_to_ms(oos_start), date_to_ms(end) + MS_PER_DAY, cfg)
    runner = FoldRunner(panel, bench_cfg, masks, "baseline", list(cfg["universe"]["small_caps"]))
    runner.fit()
    coins = list(runner.coins)
    runner.grid(coins[:1], masks.select_mask)  # warm-up (JIT compilation is not what we want to time)
    t0 = time.perf_counter()
    table, _ = runner.grid(coins, masks.select_mask)
    sim_s = time.perf_counter() - t0
    n_models = len(coins) * (len(runner.entry_grid) + len(runner.hold_grid))
    n_sims = len(table) * len(coins)
    return {
        "regime": regime["name"], "bars": panel.n_bars, "coins": len(coins),
        "configurations": len(table), "models_trained": n_models, "simulations": n_sims,
        "load_seconds": round(load_s, 3), "train_seconds": round(runner.fit_seconds, 3),
        "simulate_seconds": round(sim_s, 3),
        "seconds_per_model": round(runner.fit_seconds / max(n_models, 1), 4),
        "simulations_per_second": round(n_sims / sim_s, 1) if sim_s > 0 else None,
        "bars_per_second": round(n_sims * int(masks.select_mask.sum()) / sim_s) if sim_s > 0 else None,
        "threads": int(cfg["model"].get("num_threads", 1)),
    }
