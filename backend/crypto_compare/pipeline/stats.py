"""Small statistics shared by the pipeline steps."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..utils import MS_PER_DAY

T_MIN = 3.0               # a result must beat zero by three standard errors: dozens of patterns are tested
MONTHS_POSITIVE_MIN = 0.6  # ... and pay in at least this share of the test months
MIN_DAYS = 60             # ... over at least this many days with a trade
MARGIN = 0.5              # ... and clear the cost by half as much again: costs are an estimate, not a fact
MIN_MONTH_TRADES = 10     # a test month with fewer trades says nothing about itself


def clustered_t(values: np.ndarray, groups: np.ndarray) -> float:
    """t-statistic of the mean of ``values`` when observations of the same group move together.

    Trades opened on the same day share one market move, so they are far fewer independent
    observations than their count suggests. Each day's deviations from the mean are added up
    first, and neighbouring days are allowed to be correlated too (Newey-West, one lag).
    """
    x = np.asarray(values, dtype=np.float64)
    n = len(x)
    if n < 3:
        return 0.0
    labels, inverse = np.unique(np.asarray(groups), return_inverse=True)
    if len(labels) < 3:
        return 0.0
    sums = np.bincount(inverse, weights=x - x.mean())
    variance = float(sums @ sums) + float(sums[1:] @ sums[:-1])   # 2 x Bartlett weight 1/2 for the one lag
    variance *= len(labels) / (len(labels) - 1.0)
    return float(x.mean() * n / math.sqrt(variance)) if variance > 0 else 0.0


def isotonic(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """The closest non-decreasing sequence to ``values`` (pool adjacent violators)."""
    level = [float(v) for v in values]
    weight = [float(w) for w in weights]
    size = [1] * len(level)
    i = 0
    while i < len(level) - 1:
        if level[i] > level[i + 1] + 1e-15:
            total = weight[i] + weight[i + 1]
            level[i] = (level[i] * weight[i] + level[i + 1] * weight[i + 1]) / total if total > 0 else level[i]
            weight[i] = total
            size[i] += size[i + 1]
            del level[i + 1], weight[i + 1], size[i + 1]
            i = max(i - 1, 0)
        else:
            i += 1
    return np.repeat(level, size)


def trade_summary(net: np.ndarray, time_ms: np.ndarray, fold: np.ndarray, *, cost: float,
                  min_days: int | None = None) -> dict[str, Any]:
    """What a list of trades returned after costs, and how reliably.

    ``edge`` is true only when the trades paid with room to spare, by a wide statistical
    margin, in most test months and over enough days (``min_days``; ``MIN_DAYS`` unless a
    short history is tested week by week).
    """
    min_days = MIN_DAYS if min_days is None else int(min_days)
    net = np.asarray(net, dtype=np.float64)
    n = int(len(net))
    out: dict[str, Any] = {"n": n, "net": None, "win_rate": None, "t_stat": 0.0, "days": 0, "months": 0,
                           "months_positive": None, "edge": False}
    if n == 0:
        return out
    day = np.asarray(time_ms) // MS_PER_DAY
    months = [float(net[fold == k].mean()) for k in np.unique(fold) if (fold == k).sum() >= MIN_MONTH_TRADES]
    share = float(np.mean([m > 0 for m in months])) if months else None
    t_stat = clustered_t(net, day)
    days = int(len(np.unique(day)))
    out.update(
        net=float(net.mean()), win_rate=float((net > 0).mean()), t_stat=t_stat, days=days,
        months=len(months), months_positive=share,
        edge=bool(net.mean() >= MARGIN * cost and t_stat >= T_MIN and (share or 0.0) >= MONTHS_POSITIVE_MIN
                  and days >= min_days),
    )
    return out


def rules() -> dict[str, float]:
    return {"t_min": T_MIN, "months_positive_min": MONTHS_POSITIVE_MIN, "min_days": MIN_DAYS, "margin": MARGIN}
