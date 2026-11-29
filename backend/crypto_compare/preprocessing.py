"""Feature engineering: log returns, strictly lagged features, labels, ATR, spread estimate.

Indexing convention used across the engine
------------------------------------------
Bars are indexed ``t = 0 .. T-1``. ``r[t] = ln(close[t] / close[t-1])`` is the return
earned by holding through bar ``t``. The decision for bar ``t`` is taken at the close
of bar ``t-1``, so row ``t`` of every feature matrix may only use bars ``<= t-1``.
The label for row ``t`` is derived from ``r[t]`` (Eq. 4 and 5 of the paper).
"""
from __future__ import annotations

import numpy as np

FEATURE_SETS: dict[str, list[str]] = {
    # Eq. (4): x_{t-1} = [r_BTC,t-1 , r_ALT,t-1]
    "paper": ["leader_ret_1", "alt_ret_1"],
    "extended": [
        "leader_ret_1", "alt_ret_1", "leader_ret_2", "alt_ret_2", "leader_ret_3", "alt_ret_3",
        "leader_ret_sum5", "alt_ret_sum5", "catch_up_gap5", "leader_vol_15", "alt_vol_15",
        "alt_log_trades_1",
    ],
    # Controls
    "alt_only": ["alt_ret_1"],
    "leader_only": ["leader_ret_1"],
}

# Bars of history each feature set needs before the decision bar (drives the embargo).
LOOKBACK = {"paper": 2, "alt_only": 2, "leader_only": 2, "extended": 16}


def log_returns(close: np.ndarray) -> np.ndarray:
    """``r[t] = ln(close[t] / close[t-1])``; ``r[0]`` is NaN."""
    close = np.asarray(close, dtype=np.float64)
    out = np.full(close.shape, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        out[1:] = np.log(close[1:] / close[:-1])
    out[~np.isfinite(out)] = np.nan
    return out


def lag(values: np.ndarray, k: int = 1) -> np.ndarray:
    """Shift forward by ``k`` bars: ``out[t] = values[t-k]`` (first ``k`` entries NaN)."""
    values = np.asarray(values, dtype=np.float64)
    out = np.full(values.shape, np.nan)
    if k < len(values):
        out[k:] = values[: len(values) - k]
    return out


def rolling_sum(values: np.ndarray, window: int) -> np.ndarray:
    """Sum of the ``window`` values ending at ``t`` (inclusive); NaN until the window is full."""
    values = np.asarray(values, dtype=np.float64)
    out = np.full(values.shape, np.nan)
    if len(values) >= window:
        view = np.lib.stride_tricks.sliding_window_view(values, window)
        out[window - 1:] = view.sum(axis=1)
    return out


def rolling_std(values: np.ndarray, window: int) -> np.ndarray:
    """Standard deviation of the ``window`` values ending at ``t`` (inclusive)."""
    values = np.asarray(values, dtype=np.float64)
    out = np.full(values.shape, np.nan)
    if len(values) >= window:
        view = np.lib.stride_tricks.sliding_window_view(values, window)
        out[window - 1:] = view.std(axis=1)
    return out


def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, window: int = 14) -> np.ndarray:
    """Average true range over the ``window`` bars ending at ``t`` (simple mean)."""
    high, low, close = (np.asarray(a, dtype=np.float64) for a in (high, low, close))
    prev = np.empty_like(close)
    prev[0] = close[0]
    prev[1:] = close[:-1]
    true_range = np.maximum(high - low, np.maximum(np.abs(high - prev), np.abs(low - prev)))
    out = np.full(close.shape, np.nan)
    if len(close) >= window:
        view = np.lib.stride_tricks.sliding_window_view(true_range, window)
        out[window - 1:] = view.mean(axis=1)
    return out


def build_features(
    leader_close: np.ndarray,
    alt_close: np.ndarray,
    alt_trades: np.ndarray | None = None,
    feature_set: str = "paper",
    leader_returns: np.ndarray | None = None,
) -> tuple[np.ndarray, list[str]]:
    """Feature matrix whose row ``t`` uses information up to bar ``t-1`` only.

    ``leader_returns`` replaces the leader's return series (used by the shuffled-leader control).
    """
    if feature_set not in FEATURE_SETS:
        raise ValueError(f"unknown feature set '{feature_set}'")
    r_lead = log_returns(leader_close) if leader_returns is None else np.asarray(leader_returns, dtype=np.float64)
    r_alt = log_returns(alt_close)
    columns: dict[str, np.ndarray] = {
        "leader_ret_1": lag(r_lead, 1),
        "alt_ret_1": lag(r_alt, 1),
    }
    if feature_set == "extended":
        lead_sum5, alt_sum5 = lag(rolling_sum(r_lead, 5), 1), lag(rolling_sum(r_alt, 5), 1)
        trades = np.zeros(len(r_alt)) if alt_trades is None else np.nan_to_num(np.asarray(alt_trades, dtype=np.float64))
        columns.update({
            "leader_ret_2": lag(r_lead, 2),
            "alt_ret_2": lag(r_alt, 2),
            "leader_ret_3": lag(r_lead, 3),
            "alt_ret_3": lag(r_alt, 3),
            "leader_ret_sum5": lead_sum5,
            "alt_ret_sum5": alt_sum5,
            "catch_up_gap5": lead_sum5 - alt_sum5,  # how far the alt trails the leader's recent move
            "leader_vol_15": lag(rolling_std(r_lead, 15), 1),
            "alt_vol_15": lag(rolling_std(r_alt, 15), 1),
            "alt_log_trades_1": lag(np.log1p(trades), 1),
        })
    names = FEATURE_SETS[feature_set]
    return np.column_stack([columns[n] for n in names]), list(names)


def make_labels(returns: np.ndarray, threshold: float) -> np.ndarray:
    """``1`` where the bar's return exceeds ``threshold``, ``0`` otherwise, ``-1`` where unknown."""
    returns = np.asarray(returns, dtype=np.float64)
    labels = np.full(returns.shape, -1, dtype=np.int8)
    ok = np.isfinite(returns)
    labels[ok] = (returns[ok] > threshold).astype(np.int8)
    return labels


def valid_rows(features: np.ndarray, returns: np.ndarray) -> np.ndarray:
    """Rows with a known label and complete features."""
    return np.isfinite(returns) & np.isfinite(features).all(axis=1)


def autocorr1(returns: np.ndarray) -> float:
    """First-order autocorrelation of a return series (NaNs dropped)."""
    r = np.asarray(returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    if len(r) < 3 or r.std() == 0:
        return 0.0
    return float(np.corrcoef(r[1:], r[:-1])[0, 1])


def roll_half_spread(returns: np.ndarray) -> float:
    """Effective half-spread implied by Roll's (1984) estimator, as a fraction of price.

    Bid-ask bounce makes consecutive returns negatively correlated;
    ``spread = 2 * sqrt(-cov(r_t, r_{t-1}))``. Returns 0 when the covariance is not negative.
    """
    r = np.asarray(returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    if len(r) < 3:
        return 0.0
    cov = float(np.cov(r[1:], r[:-1])[0, 1])
    return float(np.sqrt(-cov)) if cov < 0 else 0.0
