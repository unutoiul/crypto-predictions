"""Live market screen: liquidity ranking and the lead-lag scan, on fake tickers and the synthetic market."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare import market
from crypto_compare.preprocessing import log_returns
from crypto_compare.stats_analysis import cross_correlation, immediate_sensitivity, reaction_kind
from crypto_compare.utils import MS_PER_DAY, MS_PER_MINUTE

from conftest import fetcher, now_after

NOW = 1_800_000_000_000


def ticker(symbol, trades, *, volume=1000.0, age_ms=5_000, price=2.0, change=1.5):
    return {"symbol": symbol, "lastPrice": str(price), "priceChangePercent": str(change),
            "quoteVolume": str(volume), "count": trades, "closeTime": NOW - age_ms}


# ----------------------------------------------------------------------------- liquidity ranking
def test_universe_ranks_by_trade_count_and_cuts_the_papers_tiers():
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
def test_reaction_kind_needs_the_later_correlation_to_clear_the_floor():
    assert reaction_kind({0: 0.10, -1: 0.30}) == "lagged"            # stronger one minute later
    assert reaction_kind({0: 0.20, -1: 0.15}) == "lagged"            # still 70% of the same-minute value
    assert reaction_kind({0: 0.20, -1: 0.15}, floor=0.2) == "mixed"  # ... but not on a short, noisy sample
    assert reaction_kind({0: 0.80, -1: 0.05}) == "immediate"
    assert reaction_kind({0: 0.25, -1: 0.10}) == "mixed"
    assert reaction_kind({0: -0.10, -1: 0.01}) == "mixed"


def test_scan_finds_the_planted_lag_against_both_leaders(frames):
    seen = []
    # SYNC moves with BTC in the same minute, so it stands in for a second leader (ETH)
    out = market.lead_lag(["LAGA", "LAGB", "BTC", "LAGA"], ("BTC", "SYNC"), fetcher(frames),
                          now_ms=now_after(frames), progress=lambda done, total, sym: seen.append((done, total, sym)))
    assert out["leaders"] == ["BTC", "SYNC"] and out["bars"] == 1000 and "error" not in out
    assert out["as_of_ms"] == int(frames["BTC"]["open_time"][-1]) + MS_PER_MINUTE
    assert out["window_start_ms"] == int(frames["BTC"]["open_time"][-1000])
    assert out["noise_floor"] == pytest.approx(3 / np.sqrt(999)) and out["leader_corr"] > 0.8
    assert sorted(out["results"]) == ["LAGA", "LAGB"] and out["skipped"] == {}  # a leader is never its own follower
    assert seen == [(1, 2, "LAGA"), (2, 2, "LAGB")]

    laga = out["results"]["LAGA"]
    assert laga["bars"] == 999 and laga["quiet_pct"] == 0.0
    assert laga["trades"] == int(frames["LAGA"]["trades"].tail(1000).sum())
    for leader in ("BTC", "SYNC"):
        read = laga["leaders"][leader]
        assert read["kind"] == "lagged" and read["lag1"] > 0.7 and abs(read["lag0"]) < out["noise_floor"]
    # the numbers are the engine's own cross-correlation and ISI on the same bars
    r_alt = log_returns(frames["LAGA"]["close"].to_numpy()[-1000:])
    r_btc = log_returns(frames["BTC"]["close"].to_numpy()[-1000:])
    xc = cross_correlation(r_alt, r_btc, 5)
    assert laga["leaders"]["BTC"]["lag1"] == pytest.approx(xc[-1])
    assert laga["leaders"]["BTC"]["isi"] == pytest.approx(immediate_sensitivity(xc)) and laga["leaders"]["BTC"]["isi"] < 0

    lagb = out["results"]["LAGB"]                                   # about 10% of its minutes print no trade
    assert lagb["leaders"]["BTC"]["kind"] == "lagged" and 5 < lagb["quiet_pct"] < 15
    assert out["liquidity_test"]["n"] == 2 and out["liquidity_test"]["r"] is None      # too few coins for H2


def test_scan_tells_an_immediate_reaction_from_a_late_one_and_ignores_the_open_bar(frames):
    now = now_after(frames)
    closed = market.lead_lag(["SYNC", "LAGA"], ("BTC",), fetcher(frames), now_ms=now)
    sync = closed["results"]["SYNC"]["leaders"]["BTC"]
    assert sync["kind"] == "immediate" and sync["lag0"] > 0.8 and sync["isi"] > 0.5 and closed["leader_corr"] is None
    with_open_bar = market.lead_lag(["SYNC", "LAGA"], ("BTC",), fetcher(frames, in_progress=True), now_ms=now)
    assert with_open_bar["as_of_ms"] == closed["as_of_ms"]
    assert with_open_bar["results"]["LAGA"]["leaders"]["BTC"]["lag1"] == pytest.approx(
        closed["results"]["LAGA"]["leaders"]["BTC"]["lag1"])


def test_scan_skips_coins_without_enough_bars_and_reports_a_missing_leader(frames):
    real = fetcher(frames, missing={"SYNC"})

    def fetch(pair, limit):
        if pair == "NEWUSDT":                                       # listed an hour ago
            return real("LAGAUSDT", limit)[-60:]
        if pair == "FLATUSDT":                                      # trades, but its price never moves
            return [[k[0], 1.0, 1.0, 1.0, 1.0, k[5], k[6], k[7], k[8], 0, 0, 0] for k in real("LAGAUSDT", limit)]
        if pair == "DOWNUSDT":
            raise ConnectionError("network down")
        return real(pair, limit)

    out = market.lead_lag(["LAGA", "SYNC", "NEW", "FLAT", "DOWN"], ("BTC", "ETH"), fetch, now_ms=now_after(frames))
    assert out["leaders"] == ["BTC"]                                # ETH could not be fetched: BTC alone leads
    assert out["skipped"] == {"SYNC": "no recent bars on Binance", "NEW": "only 59 recent bars",
                              "DOWN": "no recent bars on Binance"}
    assert out["results"]["FLAT"]["leaders"]["BTC"] == {"lag0": 0.0, "lag1": 0.0, "isi": 0.0, "kind": "none"}
    assert out["results"]["LAGA"]["leaders"]["BTC"]["kind"] == "lagged"

    none = market.lead_lag(["LAGA"], ("BTC", "ETH"), fetcher(frames, missing={"BTC", "ETH"}), now_ms=now_after(frames))
    assert none["results"] == {} and none["error"] == "no recent BTC or ETH data from Binance"
