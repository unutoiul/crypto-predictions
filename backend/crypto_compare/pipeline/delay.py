"""How late each coin follows Bitcoin, step by step: the tests of Kurihara & Matsumoto (2026).

A step is a minute, as in the paper, or a second when the run is built from one-second bars:
the same tests then show the delay in seconds, which is where a fast trader has to meet it.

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

LAGS = 5                 # steps before and after, as in the paper; also the steps the ISI averages
# the lags that are reported, and how far after the same step the late part of the following is added up
SHOWN = {60_000: list(range(-LAGS, LAGS + 1)), 1_000: [-30, -10, -5, -3, -2, -1, 0, 1, 2, 3, 4, 5, 10, 30, 60]}
LATE_WINDOW = {60_000: 5, 1_000: 60}
GRANGER_LAGS = {60_000: 1, 1_000: 5}   # one minute as in the paper; five seconds, so an answer two seconds late is seen
MIN_MINUTES = 1000       # steps both series need before a number is given
LATE_SHARE = 0.2         # a coin "follows late" when at least this share of its following comes after the same minute
ALPHA = 0.05             # significance level of the tests, as in the paper


def log_returns(close: np.ndarray) -> np.ndarray:
    """One-minute log returns; NaN where a price is missing."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.diff(np.log(close.astype(np.float64)))


def cross_correlation(lead: np.ndarray, coin: np.ndarray, lags: list[int] | int = LAGS) -> list[float | None]:
    """Correlation of the leader's return with the coin's return ``k`` steps later, for every ``k`` of ``lags``.

    Both series are cut to the stretch in which both are known and centred once, so a lag costs
    one pass over the data: a month of seconds has 2.6 million steps and sixty lags are wanted.
    """
    wanted = list(range(-lags, lags + 1)) if isinstance(lags, int) else list(lags)
    both = np.isfinite(lead) & np.isfinite(coin)
    if both.sum() < MIN_MINUTES:
        return [None] * len(wanted)
    first, last = int(np.argmax(both)), len(both) - int(np.argmax(both[::-1]))
    x, y = lead[first:last].copy(), coin[first:last].copy()
    known = both[first:last]
    x -= x[known].mean()
    y -= y[known].mean()
    x[~known] = 0.0
    y[~known] = 0.0
    scale = float(np.sqrt((x @ x) * (y @ y)))
    n = len(x)
    if scale == 0:
        return [None] * len(wanted)
    out: list[float | None] = []
    for k in wanted:
        if abs(k) >= n:
            out.append(None)
        else:
            out.append(float((x[: n - k] @ y[k:]) / scale) if k >= 0 else float((x[-k:] @ y[: n + k]) / scale))
    return out


def granger(cause: np.ndarray, effect: np.ndarray, lags: int = 1) -> dict[str, Any]:
    """Do the last ``lags`` steps of ``cause`` help to predict ``effect`` beyond the effect's own last steps?

    With one lag this is the paper's test: ``effect[t] = a + b * effect[t-1] + c * cause[t-1]``,
    and the F-test asks whether ``c`` is zero. On one-second bars five lags are used: a coin
    that answers two or three seconds late would pass unseen through a test of one second.
    ``coef`` is the sum of the cause's coefficients: the share of a move of the cause that the
    effect makes over those steps. Only sums of products are kept, never the design matrix:
    a month of seconds has 2.6 million rows.
    """
    both = np.isfinite(cause) & np.isfinite(effect)
    empty = {"f": None, "p": None, "coef": None, "n": int(both.sum()), "lags": lags, "significant": False}
    if both.sum() < MIN_MINUTES + lags:
        return empty
    first, last = int(np.argmax(both)), len(both) - int(np.argmax(both[::-1]))
    x, y = np.where(both, cause, 0.0)[first:last], np.where(both, effect, 0.0)[first:last]
    n = len(y) - lags
    if n < MIN_MINUTES or x.std() == 0 or y.std() == 0:
        return {**empty, "n": max(n, 0)}
    target = y[lags:]
    columns = [np.ones(n)] + [y[lags - k: len(y) - k] for k in range(1, lags + 1)] \
        + [x[lags - k: len(x) - k] for k in range(1, lags + 1)]
    size = len(columns)
    gram = np.empty((size, size))
    for i in range(size):
        for j in range(i, size):
            gram[i, j] = gram[j, i] = float(columns[i] @ columns[j])
    moment = np.array([float(column @ target) for column in columns])
    total = float(target @ target)

    def fit(keep: int) -> tuple[np.ndarray, float]:
        beta = np.linalg.solve(gram[:keep, :keep], moment[:keep])
        return beta, total - float(beta @ moment[:keep])

    try:
        beta, rss = fit(size)
        _, rss_without = fit(1 + lags)
    except np.linalg.LinAlgError:
        return {**empty, "n": n}
    free = n - size
    if rss <= 0 or free <= 0:
        return {**empty, "n": n}
    f = max(0.0, ((rss_without - rss) / lags) / (rss / free))
    p = float(scipy_stats.f.sf(f, lags, free))
    return {"f": float(f), "p": p, "coef": float(beta[1 + lags:].sum()), "n": n, "lags": lags,
            "significant": bool(p < ALPHA)}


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


def trade_counts(symbol: str, start: Any, end: Any, store: Path | None, interval: str = "1m") -> dict[str, Any]:
    """Trades of a coin over the period, and the share of its stored bars in which it traded at all."""
    counts = data_loader.read_columns(symbol, start, end, ("trades",), store=store, interval=interval)["trades"]
    minutes = int(len(counts))
    return {"trades": int(counts.sum()) if minutes else 0,
            "active_share": float((counts > 0).mean()) if minutes else None}


def structure(market: Market, leader: str, start: Any, end: Any, *, store: Path | None = None) -> dict[str, Any]:
    """The delay structure of every coin of ``market`` against ``leader``, and the H2 test across them."""
    b = market.symbols.index(leader)
    unit = market.minutes.step_ms
    lead = log_returns(market.minutes.close[:, b])
    days = max(1.0, market.minutes.n * unit / 86_400_000)
    shown, window = SHOWN[unit], LATE_WINDOW[unit]
    after = list(range(1, window + 1))
    lags = GRANGER_LAGS[unit]
    coins: dict[str, dict[str, Any]] = {}
    for j, symbol in enumerate(market.symbols):
        if j == b:
            continue
        coin = log_returns(market.minutes.close[:, j])
        rho = cross_correlation(lead, coin, shown)
        same = rho[shown.index(0)]
        later = cross_correlation(lead, coin, after)       # every step of the window, not only the ones shown
        info: dict[str, Any] = {"xcorr": rho, "isi": None, "late_share": None, "late": False}
        if same is not None and all(value is not None for value in later):
            info["isi"] = same - sum(later[:LAGS]) / LAGS
            # the late part is added up as it is: clipping each lag at zero would count the noise of sixty lags
            late_part = max(sum(later), 0.0)
            if max(same, 0.0) + late_part > 0:
                info["late_share"] = late_part / (max(same, 0.0) + late_part)
        info["follows"] = granger(lead, coin, lags)    # the leader's last steps -> the coin
        info["leads"] = granger(coin, lead, lags)      # the coin's last steps -> the leader
        info["pass_through"] = info["follows"]["coef"]
        info["late"] = bool(info["late_share"] is not None and info["late_share"] >= LATE_SHARE
                            and info["follows"]["significant"] and (info["pass_through"] or 0.0) > 0)
        counted = trade_counts(symbol, start, end, store, market.base)
        info.update(trades=counted["trades"], trades_per_day=counted["trades"] / days,
                    active_share=counted["active_share"])
        coins[symbol] = info
    names = list(coins)
    return {
        "lags": shown, "unit": "second" if unit == 1_000 else "minute", "late_window": window, "granger_lags": lags,
        "late_share_min": LATE_SHARE, "alpha": ALPHA,
        "coins": coins, "late": [name for name in names if coins[name]["late"]],
        "liquidity": liquidity_test([coins[name]["isi"] for name in names], [coins[name]["trades"] for name in names]),
    }
