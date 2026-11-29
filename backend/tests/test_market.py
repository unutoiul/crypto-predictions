"""The coin ranking: liquidity tiers on fake tickers."""
from __future__ import annotations

import pytest

from crypto_compare import market
from crypto_compare.utils import MS_PER_DAY

NOW = 1_800_000_000_000


def ticker(symbol, trades, *, volume=1000.0, age_ms=5_000, price=2.0, change=1.5):
    return {"symbol": symbol, "lastPrice": str(price), "priceChangePercent": str(change),
            "quoteVolume": str(volume), "count": trades, "closeTime": NOW - age_ms}


# ----------------------------------------------------------------------------- liquidity ranking
def test_universe_ranks_by_trade_count_and_cuts_the_liquidity_tiers():
    alts = [ticker(f"C{i:02d}USDT", 10_000 - i * 100) for i in range(60)]
    tickers = alts[::-1] + [
        ticker("ETHUSDT", 500_000, volume=4e6), ticker("BTCUSDT", 900_000, volume=6e6, price=60_000.0),
        ticker("ETHBTC", 99_999),                               # another quote currency: not listed
    ]
    out = market.build_universe(tickers)
    assert [lead["symbol"] for lead in out["leaders"]] == ["BTC", "ETH"]      # leaders first, in the configured order
    assert out["leaders"][0]["price"] == 60_000.0 and out["leaders"][0]["trades_24h"] == 900_000
    assert out["count"] == 60 and [c["symbol"] for c in out["coins"][:3]] == ["C00", "C01", "C02"]
    assert [c["rank"] for c in out["coins"]] == list(range(1, 61))
    assert out["tiers"] == {"high": 10, "mid": 40, "low": 10} and out["tier_cuts"] == [10, 50]
    assert [out["coins"][i]["tier"] for i in (0, 9, 10, 49, 50, 59)] == ["high", "high", "mid", "mid", "low", "low"]
    assert out["coins"][0] == {"symbol": "C00", "pair": "C00/USDT", "price": 2.0, "change_pct_24h": 1.5,
                               "quote_volume_24h": 1000.0, "trades_24h": 10_000, "rank": 1, "tier": "high"}
    assert out["quote_volume_24h"] == pytest.approx(60 * 1000.0 + 10e6)
    assert out["as_of_ms"] == NOW - 5_000 and out["left_out"] == {"not_trading": 0, "pegged": 0, "tokenised": 0}


def test_universe_leaves_out_pegged_tokenised_and_delisted_pairs():
    tickers = [
        ticker("BTCUSDT", 900_000), ticker("QKCUSDT", 1_600), ticker("SOLUSDT", 300_000),
        ticker("USDCUSDT", 400_000), ticker("WBETHUSDT", 2_000),        # pegged to the dollar / to ETH
        ticker("TSLABUSDT", 11_000),                                    # tokenised stock
        ticker("RNDRUSDT", 1, age_ms=10 * MS_PER_DAY),                  # delisted: its last ticker is frozen
        ticker("BCCUSDT", 0),                                           # never traded in the window
        ticker("USDT", 5),                                              # malformed: no base asset
    ]
    out = market.build_universe(tickers, tokenised=frozenset({"TSLAB"}))
    assert [c["symbol"] for c in out["coins"]] == ["SOL", "QKC"]
    assert [lead["symbol"] for lead in out["leaders"]] == ["BTC"]             # ETH has no ticker here
    assert out["left_out"] == {"not_trading": 2, "pegged": 2, "tokenised": 1}
    # without the tokenised list the stock token would be ranked like a coin
    assert "TSLAB" in [c["symbol"] for c in market.build_universe(tickers)["coins"]]
    empty = market.build_universe([])
    assert empty["coins"] == [] and empty["leaders"] == [] and empty["as_of_ms"] == 0


# ----------------------------------------------------------------------------- lead-lag scan
