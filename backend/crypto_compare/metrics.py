"""Performance metrics and overfitting controls.

* ``summarize``                 - return, Sharpe, drawdown, trade statistics
* ``deflated_sharpe_ratio``     - Bailey & Lopez de Prado (2014): is the best Sharpe still
                                  impressive once you account for how many configurations were tried?
* ``pbo_cscv``                  - Bailey, Borwein, Lopez de Prado & Zhu (2014): Probability of
                                  Backtest Overfitting via combinatorially symmetric cross-validation
"""
from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np
from scipy import stats

from ._jit import njit
from .strategy import SimResult
from .utils import MINUTES_PER_YEAR

EULER_GAMMA = 0.5772156649015329


# --------------------------------------------------------------------------- basic metrics
def max_drawdown(log_returns: np.ndarray) -> float:
    """Largest peak-to-trough loss of the equity curve, as a positive fraction."""
    if len(log_returns) == 0:
        return 0.0
    equity = np.concatenate([[1.0], np.exp(np.cumsum(log_returns))])
    peak = np.maximum.accumulate(equity)
    return float((1.0 - equity / peak).max())


def sharpe_ratio(returns: np.ndarray, periods_per_year: float | None = None) -> float:
    """Mean / standard deviation of per-bar returns; annualised when ``periods_per_year`` is given."""
    returns = np.asarray(returns, dtype=np.float64)
    if len(returns) < 2:
        return 0.0
    sd = returns.std(ddof=1)
    if not np.isfinite(sd) or sd <= 0:
        return 0.0
    ratio = float(returns.mean() / sd)
    return ratio * float(np.sqrt(periods_per_year)) if periods_per_year else ratio


@njit
def _trade_stats(lr, expo, ent, ext):
    n = lr.shape[0]
    count = 0
    for t in range(n):
        if ent[t]:
            count += 1
    pnl = np.zeros(count)
    duration = np.zeros(count)
    k = -1
    in_trade = False
    for t in range(n):
        if ent[t]:
            k += 1
            in_trade = True
        if in_trade:
            pnl[k] += lr[t]
            if expo[t] > 0.0:
                duration[k] += 1.0
        if ext[t]:
            in_trade = False
    return pnl, duration


def trade_stats(sim: SimResult) -> tuple[np.ndarray, np.ndarray]:
    """Log P&L (costs included) and duration in bars of every trade."""
    return _trade_stats(
        np.ascontiguousarray(sim.lr, dtype=np.float64), np.ascontiguousarray(sim.exposure, dtype=np.float64),
        np.ascontiguousarray(sim.entries, dtype=np.bool_), np.ascontiguousarray(sim.exits, dtype=np.bool_),
    )


def summarize(sim: SimResult, periods_per_year: float = MINUTES_PER_YEAR) -> dict[str, Any]:
    """Headline numbers for one simulated account."""
    pnl, duration = trade_stats(sim)
    n_trades = int(len(pnl))
    return {
        "total_return": sim.total_return,
        "sharpe": sharpe_ratio(sim.lr, periods_per_year),
        "max_drawdown": max_drawdown(sim.lr),
        "n_trades": n_trades,
        "hit_rate": float((pnl > 0).mean()) if n_trades else None,
        "avg_trade_return": float(np.expm1(pnl).mean()) if n_trades else None,
        "avg_duration_bars": float(duration.mean()) if n_trades else None,
        "exposure": float(sim.exposure.mean()) if len(sim.exposure) else 0.0,
        "turnover": float(sim.turnover.sum()),
        "bars": int(len(sim.lr)),
    }


def portfolio_returns(sims: list[SimResult]) -> np.ndarray:
    """Per-bar simple return of a portfolio that starts with equal weights and is never rebalanced.

    Its value is the mean of the coins' equity curves, so its total return is the mean of the
    coins' total returns: the quantity Eq. (11) maximises and every report quotes. (Rebalancing
    back to equal weights every bar would need free trades each minute and ends elsewhere.)
    """
    if not sims:
        return np.zeros(0)
    equity = np.mean([np.exp(np.cumsum(s.lr)) for s in sims], axis=0)
    previous = np.concatenate([[1.0], equity[:-1]])
    return equity / previous - 1.0


# --------------------------------------------------------------------------- Deflated Sharpe Ratio
def probabilistic_sharpe_ratio(sharpe: float, benchmark: float, n_obs: int, skew: float, kurt: float) -> float:
    """P(true Sharpe > benchmark) given the estimate's sampling error (non-annualised inputs)."""
    if n_obs < 3:
        return float("nan")
    variance = 1.0 - skew * sharpe + (kurt - 1.0) / 4.0 * sharpe ** 2
    if not np.isfinite(variance) or variance <= 0:
        return float("nan")
    return float(stats.norm.cdf((sharpe - benchmark) * np.sqrt(n_obs - 1) / np.sqrt(variance)))


def expected_max_sharpe(trial_sharpe_std: float, n_trials: int) -> float:
    """Sharpe ratio the *best of N unskilled trials* is expected to reach by luck alone."""
    if n_trials < 2 or not np.isfinite(trial_sharpe_std) or trial_sharpe_std <= 0:
        return 0.0
    return float(trial_sharpe_std * (
        (1 - EULER_GAMMA) * stats.norm.ppf(1 - 1.0 / n_trials)
        + EULER_GAMMA * stats.norm.ppf(1 - 1.0 / (n_trials * np.e))
    ))


def deflated_sharpe_ratio(returns: np.ndarray, trial_sharpes: np.ndarray,
                          periods_per_year: float = MINUTES_PER_YEAR) -> dict[str, Any]:
    """Deflated Sharpe Ratio of the chosen strategy.

    ``returns``        per-bar returns of the selected configuration
    ``trial_sharpes``  per-bar (non-annualised) Sharpe ratios of *every* configuration tried
    A value near 1 is strong evidence of skill; below ~0.8 the result is likely data mining.

    The hurdle is the Sharpe ratio the best of N zero-skill trials would reach by luck. Its
    scale is the dispersion of the trial Sharpe ratios, capped at ``1 / sqrt(n_obs - 1)``:
    the sampling error of a zero-skill Sharpe estimate, i.e. the dispersion N *independent*
    unskilled trials would show. Without the cap, configurations that lose systematically
    (for example by churning fees) widen the dispersion for reasons that have nothing to do
    with luck and make the hurdle meaninglessly high.
    """
    returns = np.asarray(returns, dtype=np.float64)
    trial_sharpes = np.asarray(trial_sharpes, dtype=np.float64)
    trial_sharpes = trial_sharpes[np.isfinite(trial_sharpes)]
    n_obs = int(len(returns))
    sharpe = sharpe_ratio(returns)
    if n_obs < 3 or returns.std() == 0:
        return {"dsr": None, "psr_zero": None, "sharpe": 0.0, "sharpe_annual": 0.0, "threshold": 0.0,
                "n_trials": int(len(trial_sharpes)), "n_obs": n_obs, "skew": None, "kurtosis": None}
    skew = float(stats.skew(returns))
    kurt = float(stats.kurtosis(returns, fisher=False))
    n_trials = int(len(trial_sharpes))
    trial_std = float(trial_sharpes.std(ddof=1)) if n_trials > 1 else 0.0
    null_std = 1.0 / float(np.sqrt(n_obs - 1))
    threshold = expected_max_sharpe(min(trial_std, null_std), n_trials)
    return {
        "dsr": probabilistic_sharpe_ratio(sharpe, threshold, n_obs, skew, kurt),
        "psr_zero": probabilistic_sharpe_ratio(sharpe, 0.0, n_obs, skew, kurt),
        "sharpe": sharpe,
        "sharpe_annual": sharpe * float(np.sqrt(periods_per_year)),
        "threshold": threshold,
        "threshold_annual": threshold * float(np.sqrt(periods_per_year)),
        "trial_sharpe_std": trial_std,
        "null_sharpe_std": null_std,
        "n_trials": n_trials,
        "n_obs": n_obs,
        "skew": skew,
        "kurtosis": kurt,
    }


# --------------------------------------------------------------------------- PBO (CSCV)
def pbo_cscv(matrix: np.ndarray, n_blocks: int = 10) -> dict[str, Any]:
    """Probability of Backtest Overfitting.

    ``matrix`` has one row per bar and one column per configuration. Rows are cut into
    ``n_blocks`` contiguous blocks; for every way of choosing half of them as "training",
    the configuration with the best training Sharpe is located in the ranking of the
    remaining "test" blocks. PBO is the share of splits in which that winner lands in the
    bottom half out of sample. Above 0.5 the selection procedure is not to be trusted.
    """
    matrix = np.asarray(matrix, dtype=np.float64)
    n_rows, n_cfg = matrix.shape if matrix.ndim == 2 else (0, 0)
    n_blocks = int(n_blocks) - int(n_blocks) % 2
    if n_cfg < 2 or n_blocks < 2 or n_rows < n_blocks * 2:
        return {"pbo": None, "n_splits": 0, "n_configs": int(n_cfg), "n_blocks": n_blocks,
                "note": "needs at least 2 configurations and 2 bars per block"}

    edges = np.linspace(0, n_rows, n_blocks + 1).astype(np.int64)
    counts = np.diff(edges).astype(np.float64)
    sums = np.stack([matrix[edges[i]: edges[i + 1]].sum(axis=0) for i in range(n_blocks)])
    squares = np.stack([(matrix[edges[i]: edges[i + 1]] ** 2).sum(axis=0) for i in range(n_blocks)])

    def block_sharpe(blocks: tuple[int, ...]) -> np.ndarray:
        idx = list(blocks)
        n = counts[idx].sum()
        mean = sums[idx].sum(axis=0) / n
        var = np.maximum(squares[idx].sum(axis=0) / n - mean ** 2, 0.0) * n / max(n - 1, 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            out = np.where(var > 0, mean / np.sqrt(var), 0.0)
        return out

    all_blocks = set(range(n_blocks))
    logits, oos_of_best, is_of_best = [], [], []
    for train in combinations(range(n_blocks), n_blocks // 2):
        test = tuple(sorted(all_blocks - set(train)))
        sharpe_train, sharpe_test = block_sharpe(train), block_sharpe(test)
        best = int(np.argmax(sharpe_train))
        rank = stats.rankdata(sharpe_test)[best]          # 1 = worst ... n_cfg = best
        omega = rank / (n_cfg + 1.0)
        logits.append(float(np.log(omega / (1.0 - omega))))
        oos_of_best.append(float(sharpe_test[best]))
        is_of_best.append(float(sharpe_train[best]))

    logits_arr = np.asarray(logits)
    slope = float(np.polyfit(is_of_best, oos_of_best, 1)[0]) if np.std(is_of_best) > 0 else None
    return {
        "pbo": float((logits_arr <= 0).mean()),
        "n_splits": int(len(logits_arr)),
        "n_configs": int(n_cfg),
        "n_blocks": n_blocks,
        "median_logit": float(np.median(logits_arr)),
        "prob_oos_loss": float((np.asarray(oos_of_best) < 0).mean()),
        "degradation_slope": slope,
        "note": "",
    }
