"""The coin ranking: which coins trade on Binance now, and how liquid each one is.

``build_universe`` ranks every coin trading against USDT by its 24-hour trade count and cuts the
ranking into liquidity tiers. Nothing here touches the network: the tickers are passed in.
"""
from __future__ import annotations

from typing import Any

from .utils import MS_PER_DAY

# The lead assets, set apart from the ranking of the other coins.
LEADERS = ("BTC", "ETH")

# Priced off another asset, so they have no price movement of their own:
# stablecoins, fiat, wrapped and staked coins, tokenised gold.
PEGGED_ASSETS = frozenset({
    'USDC', 'BUSD', 'TUSD', 'USDP', 'DAI', 'FDUSD', 'USD1', 'USDD', 'GUSD', 'USDJ', 'UST', 'USTC', 'USDS',
    'FRAX', 'LUSD', 'SUSD', 'CUSD', 'EURC', 'EURT', 'EURI', 'EUR', 'GBP', 'AUD', 'BRL', 'BIDR', 'IDRT', 'KGST',
    'WBTC', 'WETH', 'WBETH', 'BTCB', 'WBNB', 'BNSOL', 'STETH', 'CBETH', 'RETH',
    'BFUSD', 'PAXG', 'XAUT',
    'RLUSD', 'RWUSD', 'PYUSD', 'USDE', 'XUSD', 'AEUR', 'U',
})

# Liquidity tiers of the trade-count ranking: the top 10, the 11th to 50th, the rest.
TIER_CUTS = (10, 50)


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
