"""Which coins the desk follows: the leaders and the most traded coins of the moment."""
from __future__ import annotations

from typing import Any

from ..market import LEADERS, build_universe


def pick_symbols(tickers: list[dict[str, Any]], size: int, *, tokenised: frozenset[str] = frozenset()) -> list[str]:
    """BTC, ETH and the ``size`` coins with the highest 24-hour turnover against USDT.

    Pegged and tokenised assets and pairs that no longer trade are left out, as in the market
    screen. Choosing today's busiest coins looks back with hindsight: coins that faded or were
    delisted are not in the test, so long-only results over the past read better than they were.
    """
    universe = build_universe(tickers, tokenised=tokenised)
    leaders = [row["symbol"] for row in universe["leaders"]] or list(LEADERS)
    coins = sorted(universe["coins"], key=lambda coin: -coin["quote_volume_24h"])
    return leaders + [coin["symbol"] for coin in coins[: int(size)]]
