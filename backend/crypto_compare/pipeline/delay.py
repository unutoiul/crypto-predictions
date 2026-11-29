"""How late each coin follows Bitcoin, minute by minute: the tests of Kurihara & Matsumoto (2026).

The paper's two hypotheses are that Bitcoin's returns reach some coins with a delay (H1) and
that the less a coin is traded, the later it follows (H2). On one-minute log returns over the
whole period of a study, for every coin against the leader:

* the cross-correlation at lags of -5 to +5 minutes (their Fig. 3): at lag ``k`` the coin's
  return ``k`` minutes after the leader's. A coin that follows at once has all of it at lag 0;
  a late follower still shows some at +1 and beyond;
* the immediate sensitivity indicator, ISI = rho(0) - mean(rho(+1..+5)) (their Eq. 1): high
  for a coin that answers in the same minute, low for one whose answer is spread out;
* a Granger test with one lag in both directions (their Sect. 3.4): does the leader's last
  minute help to predict the coin's next one, and the coin's last minute the leader's;
* H2 across the coins of the study: the correlation of the ISI with the logarithm of the
  number of trades, tested one-sided as in their Table 2.

Significance here is statistical: over a million minutes a tiny effect is "significant".
What it is worth is the ``pass_through``, the share of a leader move that shows up in the
coin's next minute, and ``late_share``, the part of the following that comes after the same
minute. The paper finds the delay in the least-traded coins (ranked 51st and below by trade
count); the most-traded ones answer within the minute.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats as scipy_stats

from .. import data_loader
from .bars import Market

LAGS = 5                 # minutes before and after, as in the paper
MIN_MINUTES = 1000       # minutes both series need before a number is given
LATE_SHARE = 0.2         # a coin "follows late" when at least this share of its following comes after the same minute
ALPHA = 0.05             # significance level of the tests, as in the paper


def log_returns(close: np.ndarray) -> np.ndarray:
    """One-minute log returns; NaN where a price is missing."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.diff(np.log(close.astype(np.float64)))


def cross_correlation(lead: np.ndarray, coin: np.ndarray, lags: int = LAGS) -> list[float | None]:
    """Correlation of the leader's return with the coin's return ``k`` minutes later, for k = -lags .. +lags."""
    n = len(lead)
    out: list[float | None] = []
    for k in range(-lags, lags + 1):
        x, y = (lead[: n - k], coin[k:]) if k >= 0 else (lead[-k:], coin[: n + k])
        both = np.isfinite(x) & np.isfinite(y)
        if both.sum() < MIN_MINUTES or x[both].std() == 0 or y[both].std() == 0:
            out.append(None)
        else:
            out.append(float(np.corrcoef(x[both], y[both])[0, 1]))
    return out


def granger(cause: np.ndarray, effect: np.ndarray) -> dict[str, Any]:
    """Does the last minute of ``cause`` help to predict ``effect`` beyond the effect's own last minute?

    One lag, as in the paper: ``effect[t] = a + b * effect[t-1] + c * cause[t-1]``. The F-test asks
    whether ``c`` is zero; ``coef`` is ``c`` itself, the share of a move of the cause that the
    effect makes a minute later.
    """
    y, own, other = effect[1:], effect[:-1], cause[:-1]
    known = np.isfinite(y) & np.isfinite(own) & np.isfinite(other)
    n = int(known.sum())
    empty = {"f": None, "p": None, "coef": None, "n": n, "significant": False}
    if n < MIN_MINUTES or own[known].std() == 0 or other[known].std() == 0:
        return empty
    target = y[known]
    full = np.column_stack([np.ones(n), own[known], other[known]])

    def fit(design: np.ndarray) -> tuple[np.ndarray, float]:
        beta = np.linalg.solve(design.T @ design, design.T @ target)
        rest = target - design @ beta
        return beta, float(rest @ rest)

    try:
        beta, rss = fit(full)
        _, rss_without = fit(full[:, :2])
    except np.linalg.LinAlgError:
        return empty
    if rss <= 0:
        return empty
    f = max(0.0, (rss_without - rss) / (rss / (n - 3)))
    p = float(scipy_stats.f.sf(f, 1, n - 3))
    return {"f": float(f), "p": p, "coef": float(beta[2]), "n": n, "significant": bool(p < ALPHA)}


def liquidity_test(isi: list[float], trades: list[float]) -> dict[str, Any] | None:
    """H2: is the ISI higher for the more-traded coins? Pearson correlation with log trades, one-sided."""
    pairs = [(math.log(t), i) for i, t in zip(isi, trades) if i is not None and t and t > 0]
    n = len(pairs)
    if n < 4:
        return None
    x, y = (np.array(values) for values in zip(*pairs))
    if x.std() == 0 or y.std() == 0:
        return None
    r = float(np.corrcoef(x, y)[0, 1])
    if abs(r) >= 1.0:
        return {"r": r, "t": None, "p": 0.0 if r > 0 else 1.0, "n": n, "supported": r > 0}
    t = r * math.sqrt((n - 2) / (1.0 - r * r))
    p = float(scipy_stats.t.sf(t, n - 2))
    return {"r": r, "t": float(t), "p": p, "n": n, "supported": bool(p < ALPHA)}


def trade_counts(symbol: str, start: Any, end: Any, store: Path | None) -> dict[str, Any]:
    """Trades of a coin over the period, and the share of its stored minutes in which it traded at all."""
    counts = data_loader.read_columns(symbol, start, end, ("trades",), store=store)["trades"]
    minutes = int(len(counts))
    return {"trades": int(counts.sum()) if minutes else 0,
            "active_share": float((counts > 0).mean()) if minutes else None}


def structure(market: Market, leader: str, start: Any, end: Any, *, store: Path | None = None) -> dict[str, Any]:
    """The delay structure of every coin of ``market`` against ``leader``, and the H2 test across them."""
    b = market.symbols.index(leader)
    lead = log_returns(market.minutes.close[:, b])
    days = max(1.0, market.minutes.n / 1440.0)
    centre = LAGS
    coins: dict[str, dict[str, Any]] = {}
    for j, symbol in enumerate(market.symbols):
        if j == b:
            continue
        coin = log_returns(market.minutes.close[:, j])
        rho = cross_correlation(lead, coin)
        same, later = rho[centre], rho[centre + 1:]
        info: dict[str, Any] = {"xcorr": rho, "isi": None, "late_share": None, "late": False}
        if same is not None and all(value is not None for value in later):
            info["isi"] = same - sum(later) / len(later)
            follows = max(same, 0.0) + sum(max(value, 0.0) for value in later)
            if follows > 0:
                info["late_share"] = sum(max(value, 0.0) for value in later) / follows
        info["follows"] = granger(lead, coin)          # the leader's last minute -> the coin
        info["leads"] = granger(coin, lead)            # the coin's last minute -> the leader
        info["pass_through"] = info["follows"]["coef"]
        info["late"] = bool(info["late_share"] is not None and info["late_share"] >= LATE_SHARE
                            and info["follows"]["significant"] and (info["pass_through"] or 0.0) > 0)
        counted = trade_counts(symbol, start, end, store)
        info.update(trades=counted["trades"], trades_per_day=counted["trades"] / days,
                    active_share=counted["active_share"])
        coins[symbol] = info
    names = list(coins)
    return {
        "lags": list(range(-LAGS, LAGS + 1)), "late_share_min": LATE_SHARE, "alpha": ALPHA,
        "coins": coins, "late": [name for name in names if coins[name]["late"]],
        "liquidity": liquidity_test([coins[name]["isi"] for name in names], [coins[name]["trades"] for name in names]),
    }
