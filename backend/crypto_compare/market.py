"""Live market screen: which coins are liquid, and which follow the leaders late.

Two read-outs of public Binance data, both following Kurihara & Matsumoto (2026):

``build_universe``  every coin trading now, ranked by 24-hour trade count - the paper's
                    liquidity measure (section 3.2) - and cut into tiers.
``lead_lag``        cross-correlation of each coin's one-minute returns with each leader's
                    over the most recent closed bars: the same minute, one minute later, the
                    ISI of Eq. 1, and the paper's liquidity test (H2) across all coins.

Nothing here touches the network: the tickers and the kline fetcher are passed in.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

import numpy as np

from .live import Fetcher, closed_bars, safe_fetch
from .preprocessing import log_returns
from .stats_analysis import cross_correlation, immediate_sensitivity, liquidity_test, reaction_kind
from .utils import MS_PER_DAY, MS_PER_MINUTE, pair_symbol

# BTC is the paper's leading asset; it names ETH as the one to test next (footnote 8, section 5).
LEADERS = ("BTC", "ETH")

# Priced off another asset, so they have no price movement of their own (excluded in the paper's Fig. 2):
# stablecoins, fiat, wrapped and staked coins, tokenised gold.
PEGGED_ASSETS = frozenset({
    'USDC', 'BUSD', 'TUSD', 'USDP', 'DAI', 'FDUSD', 'USD1', 'USDD', 'GUSD', 'USDJ', 'UST', 'USTC', 'USDS',
    'FRAX', 'LUSD', 'SUSD', 'CUSD', 'EURC', 'EURT', 'EURI', 'EUR', 'GBP', 'AUD', 'BRL', 'BIDR', 'IDRT', 'KGST',
    'WBTC', 'WETH', 'WBETH', 'BTCB', 'WBNB', 'BNSOL', 'STETH', 'CBETH', 'RETH',
    'BFUSD', 'PAXG', 'XAUT',
    'RLUSD', 'RWUSD', 'PYUSD', 'USDE', 'XUSD', 'AEUR', 'U',
})

# The paper's size classes (footnote 5: top 10, 11th to 50th, the rest), applied to the trade-count ranking.
TIER_CUTS = (10, 50)

MIN_BARS = 120      # fewer one-minute returns than this and a correlation is not worth showing
NOISE_SIGMAS = 3.0  # a correlation below 3 / sqrt(bars) cannot be told from zero
MAX_LAG = 15        # minutes after the leader's move over which a coin's answer is measured
ISI_LAGS = 5        # the paper's ISI (Eq. 1) averages the first five minutes

Progress = Callable[[int, int, str], None]


# --------------------------------------------------------------------------- liquidity ranking
def build_universe(tickers: list[dict[str, Any]], *, quote: str = "USDT", leaders: tuple[str, ...] = LEADERS,
                   pegged: frozenset[str] = PEGGED_ASSETS, tokenised: frozenset[str] = frozenset(),
                   now_ms: int | None = None) -> dict[str, Any]:
    """Rank the coins trading against ``quote`` from Binance's 24-hour tickers.

    ``tokenised`` are base assets that track something outside crypto (stocks, ETFs). They are
    left out together with the pegged assets and the pairs that no longer trade; ``left_out``
    counts each group. ``now_ms`` defaults to the newest ticker, so a wrong local clock is harmless.
    """
    rows = [t for t in tickers if str(t.get("symbol", "")).endswith(quote) and len(t["symbol"]) > len(quote)]
    if now_ms is None:
        now_ms = max((int(t["closeTime"]) for t in rows), default=0)
    left_out = {"not_trading": 0, "pegged": 0, "tokenised": 0}
    found: dict[str, dict[str, Any]] = {}
    for t in rows:
        base = t["symbol"][: -len(quote)]
        # A delisted pair keeps its last ticker forever, so "traded today" needs the ticker's own age.
        if int(t["count"]) <= 0 or now_ms - int(t["closeTime"]) > MS_PER_DAY:
            left_out["not_trading"] += 1
        elif base in tokenised:
            left_out["tokenised"] += 1
        elif base in pegged:
            left_out["pegged"] += 1
        else:
            found[base] = {
                "symbol": base, "pair": f"{base}/{quote}", "price": float(t["lastPrice"]),
                "change_pct_24h": float(t["priceChangePercent"]),
                "quote_volume_24h": float(t["quoteVolume"]), "trades_24h": int(t["count"]),
            }

    lead_rows = [found.pop(name) for name in leaders if name in found]
    coins = sorted(found.values(), key=lambda c: (-c["trades_24h"], c["symbol"]))
    for rank, coin in enumerate(coins, start=1):
        coin["rank"] = rank
        coin["tier"] = "high" if rank <= TIER_CUTS[0] else "mid" if rank <= TIER_CUTS[1] else "low"
    return {
        "as_of_ms": now_ms, "quote": quote, "leaders": lead_rows, "coins": coins, "count": len(coins),
        "tiers": {name: sum(c["tier"] == name for c in coins) for name in ("high", "mid", "low")},
        "tier_cuts": list(TIER_CUTS), "left_out": left_out,
        "quote_volume_24h": sum(c["quote_volume_24h"] for c in lead_rows + coins),
    }


# --------------------------------------------------------------------------- lead-lag scan
def _on_grid(bars: dict[int, tuple[float, float]], grid: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Closes and trade counts on the leader's minutes.

    A minute the coin did not print keeps its previous close with zero trades, as in the research panels.
    """
    close = np.full(len(grid), np.nan)
    trades = np.zeros(len(grid))
    last = np.nan
    for i, ts in enumerate(grid):
        if ts in bars:
            last, trades[i] = bars[ts]
        close[i] = last
    return close, trades


def lead_lag(symbols: list[str], leaders: tuple[str, ...], fetch: Fetcher, *, bars: int = 1000,
             quote: str = "USDT", now_ms: int | None = None, max_lag: int = MAX_LAG, workers: int = 12,
             progress: Progress | None = None) -> dict[str, Any]:
    """How each coin's one-minute returns line up with each leader's over the last ``bars`` closed minutes.

    Per coin and leader: ``lag0`` (same minute), ``lag1`` (the leader moved one minute earlier),
    ``profile`` (the correlation with the leader's move 0, 1, ... ``max_lag`` minutes earlier),
    ``later`` (the sum of the profile from minute 2 on: how much of the answer comes after the
    first minute), ``peak_lag`` / ``peak`` (the later minute with the strongest correlation),
    ``isi`` and ``kind``: ``lagged`` (still answering one minute later), ``slow`` (the answer comes
    two or more minutes later), ``immediate``, ``mixed``, or ``none`` when nothing clears the
    noise floor. ``quiet_pct`` is the share of minutes in which the coin did not trade: a late
    reaction there is mostly a stale price. Coins without enough recent bars go to ``skipped``.
    """
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    out: dict[str, Any] = {
        "leaders": [], "requested_bars": bars, "bars": 0, "window_start_ms": None, "as_of_ms": None,
        "noise_floor": None, "leader_corr": None, "results": {}, "skipped": {}, "liquidity_test": None,
    }
    lead_bars = {}
    for name in leaders:
        found = closed_bars(safe_fetch(fetch, pair_symbol(name, quote), bars) or [], now_ms)
        if len(found) > MIN_BARS:
            lead_bars[name] = found
    if not lead_bars:
        out["error"] = f"no recent {' or '.join(leaders)} data from Binance"
        return out

    grid = sorted(next(iter(lead_bars.values())))  # the first leader's minutes are the clock
    lead_returns = {name: log_returns(_on_grid(found, grid)[0]) for name, found in lead_bars.items()}
    names = list(lead_returns)
    out.update(leaders=names, bars=len(grid), window_start_ms=grid[0], as_of_ms=grid[-1] + MS_PER_MINUTE,
               noise_floor=NOISE_SIGMAS / np.sqrt(len(grid) - 1), max_lag=int(max_lag),
               later_floor=NOISE_SIGMAS * np.sqrt(max(max_lag - 1, 1)) / np.sqrt(len(grid) - 1))
    if len(names) > 1:
        out["leader_corr"] = cross_correlation(lead_returns[names[1]], lead_returns[names[0]], 0)[0]

    def measure(sym: str) -> tuple[dict[str, Any] | None, str]:
        found = closed_bars(safe_fetch(fetch, pair_symbol(sym, quote), bars) or [], now_ms)
        close, trades = _on_grid(found, grid)
        r_alt = log_returns(close)
        n = int(np.isfinite(r_alt).sum())
        if n < MIN_BARS:
            return None, f"only {n} recent bars" if found else "no recent bars on Binance"
        listed = np.isfinite(close)
        floor = NOISE_SIGMAS / np.sqrt(n)
        item: dict[str, Any] = {"bars": n, "trades": int(trades[listed].sum()),
                                "quiet_pct": float((trades[listed] == 0).mean() * 100), "leaders": {}}
        later_floor = NOISE_SIGMAS * np.sqrt(max(max_lag - 1, 1)) / np.sqrt(n)
        for name, r_lead in lead_returns.items():
            xc = cross_correlation(r_alt, r_lead, max_lag)
            profile = [float(xc[-k]) for k in range(max_lag + 1)]
            later = float(sum(profile[2:]))
            peak_lag = int(np.argmax(profile[1:])) + 1
            clear = max(abs(xc[0]), abs(xc[-1])) >= floor
            kind = reaction_kind(xc, floor) if clear else "none"
            # the answer that comes two or more minutes late, as a whole and at its strongest minute
            if kind != "lagged" and later >= later_floor and peak_lag >= 2 and profile[peak_lag] >= floor:
                kind = "slow"
            item["leaders"][name] = {"lag0": xc[0], "lag1": xc[-1], "isi": immediate_sensitivity(xc, min(ISI_LAGS, max_lag)),
                                     "kind": kind, "profile": profile, "later": later, "peak_lag": peak_lag,
                                     "peak": profile[peak_lag]}
        return item, ""

    todo = [s for s in dict.fromkeys(symbols) if s not in leaders]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as pool:
        for done, (sym, (item, reason)) in enumerate(zip(todo, pool.map(measure, todo)), start=1):
            if item is None:
                out["skipped"][sym] = reason
            else:
                out["results"][sym] = item
            if progress:
                progress(done, len(todo), sym)

    measured = list(out["results"].values())
    out["liquidity_test"] = liquidity_test([m["leaders"][names[0]]["isi"] for m in measured],
                                           [m["trades"] for m in measured])
    return out
