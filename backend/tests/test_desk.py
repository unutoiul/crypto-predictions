"""The trade desk on a synthetic hourly market where the right answer is known.

BTC and ETH lead. Four coins repeat Bitcoin's move one hour late (a real, forecastable edge) and
one coin is pure noise. A second market has no link at all: there the desk must find no edge.
Nothing here touches the network.
"""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest

from crypto_compare.desk import backdrop, bars, events, forecast, universe
from crypto_compare.utils import date_to_ms

HOUR = bars.HOUR_MS
DAY = 24 * HOUR
START = date_to_ms("2025-01-01")
HOURS = 24 * 150
FOLLOWERS = ["FOLA", "FOLB", "FOLC", "FOLD"]
SYMBOLS = ["BTC", "ETH", *FOLLOWERS, "NOISE"]
SETTINGS = {
    "horizons": [1], "cost_bps": 5, "test_days": 10, "min_train_days": 30, "buckets": 10, "seed": 42,
    "num_threads": 2, "model": {"n_estimators": 40, "learning_rate": 0.1, "num_leaves": 7, "min_data_in_leaf": 50},
}


def make_returns(planted: bool, hours: int = HOURS, seed: int = 3) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    btc = rng.normal(0.0, 0.006, hours)
    late = np.concatenate([[0.0], btc[:-1]])
    out = {"BTC": btc, "ETH": 0.8 * btc + rng.normal(0.0, 0.003, hours)}
    for name in FOLLOWERS:
        out[name] = (0.9 * late if planted else 0.0) + rng.normal(0.0, 0.002 if planted else 0.006, hours)
    out["NOISE"] = rng.normal(0.0, 0.006, hours)
    return out


def make_klines(returns: dict[str, np.ndarray], seed: int = 11) -> dict[str, list[list]]:
    """Binance-shaped hourly klines: every bar opens at the previous close."""
    rng = np.random.default_rng(seed)
    out = {}
    for i, (symbol, r) in enumerate(returns.items()):
        close = 100.0 * (i + 1) * np.exp(np.cumsum(r))
        open_ = np.concatenate([[100.0 * (i + 1)], close[:-1]])
        wiggle = np.abs(rng.normal(0.0, 0.001, len(r)))
        high, low = np.maximum(open_, close) * (1 + wiggle), np.minimum(open_, close) * (1 - wiggle)
        volume = rng.uniform(5e5, 1.5e6, len(r))
        ts = START + np.arange(len(r), dtype=np.int64) * HOUR
        out[f"{symbol}USDT"] = [[int(t), o, h, lo, c, v / c, int(t) + HOUR - 1, v, 100, 0.5 * v / c, 0.5 * v, 0]
                                for t, o, h, lo, c, v in zip(ts, open_, high, low, close, volume)]
    return out


def fake_fetch(klines):
    calls = []

    def fetch(pair, interval, start_ms, end_ms):
        calls.append((pair, start_ms, end_ms))
        if pair not in klines:
            return None
        return [k for k in klines[pair] if start_ms <= k[0] < end_ms]

    fetch.calls = calls
    return fetch


@pytest.fixture(scope="module")
def klines():
    return make_klines(make_returns(planted=True))


@pytest.fixture(scope="module")
def panel(klines, tmp_path_factory):
    root = tmp_path_factory.mktemp("desk-data")
    bars.update(SYMBOLS, fake_fetch(klines), start_ms=START, now_ms=START + HOURS * HOUR, root=root)
    return bars.load_panel(SYMBOLS, root=root)


@pytest.fixture(scope="module")
def trained(panel, tmp_path_factory):
    root = tmp_path_factory.mktemp("desk-reports")
    logs = []
    return {"report": forecast.train(panel, SETTINGS, root=root, log=logs.append), "root": root, "logs": logs}


# ----------------------------------------------------------------------------- hourly bars
def test_only_closed_hours_are_stored_and_updates_are_incremental(klines, tmp_path):
    fetch = fake_fetch(klines)
    now = START + 100 * HOUR + 20 * 60_000                  # twenty minutes into hour 100
    assert bars.update_symbol("BTC", fetch, start_ms=START, now_ms=now, root=tmp_path) == 100
    stored = bars.read_symbol("BTC", tmp_path)
    assert stored["ts"].max() == START + 99 * HOUR           # hour 100 is still in progress
    assert bars.update_symbol("BTC", fetch, start_ms=START, now_ms=now, root=tmp_path) == 100
    assert len(fetch.calls) == 1                             # nothing new: no second request
    assert bars.update_symbol("BTC", fetch, start_ms=START, now_ms=now + 3 * HOUR, root=tmp_path) == 103
    assert fetch.calls[-1][1] == START + 100 * HOUR          # only the missing hours were asked for
    assert bars.update_symbol("GHOST", fetch, start_ms=START, now_ms=now, root=tmp_path) is None


def test_a_longer_history_is_fetched_once(klines, tmp_path):
    fetch = fake_fetch(klines)
    now = START + 300 * HOUR
    bars.update_symbol("ETH", fetch, start_ms=START + 200 * HOUR, now_ms=now, root=tmp_path)
    assert bars.update_symbol("ETH", fetch, start_ms=START + 50 * HOUR, now_ms=now, root=tmp_path) == 250
    before = len(fetch.calls)
    # asking for more than the exchange has (the coin was not listed yet) does not keep re-asking
    bars.update_symbol("ETH", fetch, start_ms=START - 500 * HOUR, now_ms=now, root=tmp_path)
    bars.update_symbol("ETH", fetch, start_ms=START - 500 * HOUR, now_ms=now, root=tmp_path)
    assert len(fetch.calls) == before + 1


def test_panel_aligns_coins_on_one_gap_free_clock(klines, tmp_path):
    fetch = fake_fetch({**klines, "NOISEUSDT": [k for k in klines["NOISEUSDT"][40:200] if k[0] != START + 60 * HOUR]})
    bars.update(["BTC", "NOISE"], fetch, start_ms=START, now_ms=START + 200 * HOUR, root=tmp_path)
    panel = bars.load_panel(["BTC", "NOISE"], root=tmp_path)
    assert panel.n_hours == 200 and (np.diff(panel.ts) == HOUR).all()
    noise = panel.close[:, 1]
    assert np.isnan(noise[:40]).all() and np.isnan(noise[60]) and np.isfinite(noise[61:]).all()   # listed late, one hour missing
    assert panel.tail(24).n_hours == 24 and panel.tail(24).ts[-1] == panel.ts[-1]


# ----------------------------------------------------------------------------- inputs and outcomes
def test_inputs_never_use_a_bar_that_closes_later(panel):
    names, features = forecast.build_features(panel)
    cut = 2000
    changed = bars.HourPanel(panel.ts, panel.symbols, *(getattr(panel, f).copy() for f in bars.FIELDS))
    rng = np.random.default_rng(0)
    for field in bars.FIELDS:
        getattr(changed, field)[cut + 1:] *= rng.uniform(0.5, 1.5, (panel.n_hours - cut - 1, len(panel.symbols)))
    _, after = forecast.build_features(changed)
    np.testing.assert_array_equal(features[:cut + 1], after[:cut + 1])
    assert not np.array_equal(features[cut + 1:], after[cut + 1:], equal_nan=True)
    assert forecast.usable_rows(features, names)[:168].sum() == 0 and forecast.usable_rows(features, names)[168:].all()


def test_the_outcome_is_the_trade_from_the_next_open(panel):
    for horizon in (1, 4, 24):
        fwd = forecast.forward_returns(panel, horizon)
        t = 500
        np.testing.assert_allclose(fwd[t], np.log(panel.close[t + horizon] / panel.open[t + 1]))
        assert np.isnan(fwd[-horizon:]).all() and np.isfinite(fwd[:-horizon]).all()


def test_training_stops_before_the_test_month_starts():
    bounds = forecast.fold_bounds(24 * 100, 24, test_days=30, min_train_days=30)
    assert bounds == [(24 * 30 - 24, 24 * 30, 24 * 60), (24 * 60 - 24, 24 * 60, 24 * 90), (24 * 90 - 24, 24 * 90, 24 * 100)]
    # the last training outcome ends at the close of the hour before the test month opens
    assert all(train_end + 24 == start for train_end, start, _ in bounds)


def test_t_statistic_allows_for_correlated_days():
    rng = np.random.default_rng(1)
    noise = rng.normal(0.0, 1.0, 400)
    assert abs(forecast.mean_t_stat(noise)) < 3
    assert forecast.mean_t_stat(noise + 0.5) > 6
    trending = np.repeat(rng.normal(0.3, 1.0, 40), 10)       # each value repeated ten days: ten times fewer facts
    assert forecast.mean_t_stat(trending, lags=10) < 0.6 * forecast.mean_t_stat(trending, lags=1)
    assert forecast.mean_t_stat(np.array([1.0, 2.0])) == 0.0


# ----------------------------------------------------------------------------- the walk-forward test
def test_a_planted_lag_is_found_and_pays_after_costs(trained):
    check = trained["report"]["validation"]["1"]
    assert check["auc"] > 0.7 and check["rows"] > 20_000 and len(check["folds"]) == 12
    table = check["buckets"]
    assert [row["side"] for row in table] == ["short"] * 5 + ["long"] * 5        # the side comes from the forecast
    assert table[0]["up_rate"] < 0.2 < 0.8 < table[-1]["up_rate"]
    assert table[0]["edge"] and table[-1]["edge"] and not table[4]["edge"] and not table[5]["edge"]
    assert table[-1]["net"] > 0.003 and table[-1]["t_stat"] > 10 and table[-1]["folds_positive"] == 1.0
    signals = check["signals"]
    assert signals["long"]["hit_rate"] > 0.7 and signals["short"]["net"] > 0 and len(signals["long"]["folds"]) == 12
    coins = check["coins"]
    assert coins["FOLA"]["auc"] > 0.9 and coins["FOLA"]["net"] > 0
    assert abs(coins["BTC"]["auc"] - 0.5) < 0.06                                   # nothing leads the leader
    assert 0.55 < check["band_coverage"] < 0.9 and check["typical_move"] > 0
    top = max(trained["report"]["importance"]["1"].items(), key=lambda kv: kv[1])[0]
    assert top == "btc_ret_1"
    assert any("walk-forward" in line for line in trained["logs"])


def test_noise_shows_no_edge(tmp_path):
    klines = make_klines(make_returns(planted=False, seed=5))
    bars.update(SYMBOLS, fake_fetch(klines), start_ms=START, now_ms=START + HOURS * HOUR, root=tmp_path / "data")
    panel = bars.load_panel(SYMBOLS, root=tmp_path / "data")
    report = forecast.train(panel, SETTINGS, root=tmp_path / "reports")
    check = report["validation"]["1"]
    assert abs(check["auc"] - 0.5) < 0.03
    assert not any(row["edge"] for row in check["buckets"])
    assert check["signals"] == {"long": None, "short": None}
    assert all(coin["signals"] == 0 and coin["net"] is None for coin in check["coins"].values())


def test_costs_decide_whether_a_bucket_pays(panel):
    names, features = forecast.build_features(panel)
    fwd = forecast.forward_returns(panel, 1)
    oos = forecast.walk_forward(features, fwd, forecast.usable_rows(features, names), SETTINGS, 1)
    cuts = forecast.bucket_cuts(oos["p"], 10)
    cheap = forecast.edge_table(oos, panel.ts, cuts, cost=0.0005, horizon=1)
    dear = forecast.edge_table(oos, panel.ts, cuts, cost=0.05, horizon=1)
    assert cheap[-1]["edge"] and not any(row["edge"] for row in dear)
    assert cheap[-1]["net"] - dear[-1]["net"] == pytest.approx(0.05 - 0.0005)
    assert cheap[-1]["up_rate"] == dear[-1]["up_rate"]
    # a bucket that only just clears the cost is not an edge: the cost itself is an estimate
    thin = forecast.edge_table(oos, panel.ts, cuts, cost=cheap[-1]["mean_move"] / 1.2, horizon=1)
    assert thin[-1]["net"] > 0 and thin[-1]["t_stat"] > 3 and not thin[-1]["edge"]
    np.testing.assert_allclose(forecast.trade_returns(np.log([1.02, 0.97]), "short", 0.001), [-0.021, 0.029])


# ----------------------------------------------------------------------------- the live read-out
def test_live_forecasts_and_the_record_since_training(trained, klines, tmp_path):
    report, root = trained["report"], trained["root"]
    assert report["live_from_ms"]["1"] == START + HOURS * HOUR            # the first hour the final model has not seen
    # 72 more hours pass
    later = make_klines(make_returns(planted=True, hours=HOURS + 72))
    bars.update(SYMBOLS, fake_fetch(later), start_ms=START, now_ms=START + (HOURS + 72) * HOUR, root=tmp_path)
    panel = bars.load_panel(SYMBOLS, root=tmp_path, start_ms=START + (HOURS - 400) * HOUR)
    out = forecast.live(report, panel, root=root)
    assert out["as_of_ms"] == START + (HOURS + 72) * HOUR and out["next_update_ms"] == out["as_of_ms"] + HOUR
    by_symbol = {f["symbol"]: f for f in out["forecasts"]}
    assert set(by_symbol) == set(SYMBOLS) and by_symbol["FOLA"]["price"] > 0
    now = by_symbol["FOLA"]["horizons"]["1"]
    assert 0 < now["p_up"] < 1 and now["side"] in ("long", "short") and now["expected_move"] > 0
    assert now["status"] in ("edge", "weak", "none")
    # the last BTC hour decides the followers' next hour: a confident forecast points the same way
    btc_last = np.log(panel.close[-1, 0] / panel.close[-2, 0])
    if abs(btc_last) > 0.004:
        assert (now["p_up"] > 0.5) == (btc_last > 0)
    record = out["record"]["1"]
    assert record["from_ms"] == START + HOURS * HOUR
    assert record["forecasts"] == 73 * len(SYMBOLS) and record["scored"] == 72 * len(SYMBOLS)   # the newest hour is pending
    assert record["signals"] > 50 and record["hit_rate"] > 0.75 and record["net"] > 0 and record["auc"] > 0.7
    assert len(record["recent"]) == 25 and record["recent"][0]["move"] is None                 # newest first, still open
    assert record["recent"][-1]["net"] is not None

    renamed = {**report, "features": report["features"][::-1]}
    with pytest.raises(ValueError, match="other inputs"):
        forecast.live(renamed, panel, root=root)


def test_universe_takes_the_leaders_and_the_busiest_coins():
    now = 1_800_000_000_000

    def ticker(symbol, volume):
        return {"symbol": symbol, "lastPrice": "2", "priceChangePercent": "1", "quoteVolume": str(volume),
                "count": 1000, "closeTime": now}

    tickers = [ticker("AAAUSDT", 5e6), ticker("BBBUSDT", 9e6), ticker("CCCUSDT", 1e6), ticker("USDCUSDT", 9e9),
               ticker("STOCKUSDT", 8e9), ticker("ETHUSDT", 3e9), ticker("BTCUSDT", 7e9)]
    assert universe.pick_symbols(tickers, 2, tokenised=frozenset({"STOCK"})) == ["BTC", "ETH", "BBB", "AAA"]


# ----------------------------------------------------------------------------- backdrop
def daily(days=400, *, btc_drift=0.004, alt_drift=0.006, **series):
    ts = START + np.arange(days, dtype=np.int64) * DAY
    btc = 100.0 * np.exp(np.arange(days) * btc_drift)
    alts = np.column_stack([50.0 * (k + 1) * np.exp(np.arange(days) * alt_drift) for k in range(4)])
    filled = {name: np.asarray(values, dtype=float) for name, values in series.items()}
    return backdrop.Daily(ts, btc, alts, filled)


def test_gauges_read_a_friendly_and_a_hostile_market():
    good = daily(fear_greed=np.full(400, 20.0), dollar=np.linspace(130, 100, 400), stocks=np.linspace(4000, 5000, 400),
                 yields=np.linspace(8.0, 4.0, 400), vix=np.full(400, 14.0), funding=np.full(400, -0.0001),
                 stablecoins=np.linspace(100, 140, 400))
    states = {g["key"]: g["state"] for g in backdrop.read(good)}
    assert states == {"btc_trend": "tailwind", "breadth": "tailwind", "alts_vs_btc": "tailwind",
                      "btc_volatility": "neutral", "funding": "tailwind", "fear_greed": "tailwind",
                      "stablecoins": "tailwind", "dollar": "tailwind", "stocks": "tailwind", "yields": "tailwind",
                      "vix": "tailwind"}
    out = backdrop.summary(good)
    assert out["score"] == 10 and out["verdict"] == "tailwinds" and out["tailwinds"] == 10 and out["headwinds"] == 0

    bad = daily(btc_drift=-0.004, alt_drift=-0.008, fear_greed=np.full(400, 80.0), dollar=np.linspace(100, 130, 400),
                stocks=np.linspace(5000, 4000, 400), yields=np.linspace(4.0, 8.0, 400), vix=np.full(400, 30.0),
                funding=np.full(400, 0.0005), stablecoins=np.linspace(140, 100, 400))
    states = {g["key"]: g["state"] for g in backdrop.read(bad)}
    assert set(states.values()) == {"headwind", "neutral"} and states["btc_volatility"] == "neutral"
    assert backdrop.summary(bad)["verdict"] == "headwinds"
    # a gauge without data is left out instead of being guessed
    assert {g["key"] for g in backdrop.read(daily())} == {"btc_trend", "breadth", "alts_vs_btc", "btc_volatility"}


def test_series_are_aligned_without_looking_ahead():
    ts = START + np.arange(5, dtype=np.int64) * DAY
    points = [(START + DAY + 5 * HOUR, 1.0), (START + 3 * DAY + 23 * HOUR, 2.0), (START + 4 * DAY + DAY, 9.0)]
    np.testing.assert_array_equal(backdrop.align(ts, points), [np.nan, 1.0, 1.0, 2.0, 2.0])
    np.testing.assert_array_equal(backdrop.align(ts, []), [np.nan] * 5)


def test_backdrop_from_hourly_bars_and_its_evidence(panel):
    sources = {"fear_greed": [(START + k * DAY, 50.0) for k in range(150)],
               "funding": [(START + k * 8 * HOUR, 0.0001) for k in range(450)]}
    data = backdrop.assemble(panel, sources, {"notes": [("dominance", "Bitcoin's share", "55%", "why")]})
    assert len(data.ts) == 150 and data.alts.shape == (150, 5)                  # the leaders are not in the basket
    assert data.btc[-1] == panel.close[-1, 0] and data.btc[0] == panel.close[23, 0]
    assert data.series["funding"][10] == pytest.approx(0.0001)
    out = backdrop.summary(data)
    assert out["context"][0]["label"] == "Bitcoin's share" and out["context"][0]["scored"] is False
    assert {g["key"] for g in out["gauges"]} >= {"breadth", "alts_vs_btc", "funding", "fear_greed"}
    assert out["evidence"]["lookahead_days"] == 7 and len(out["evidence"]["groups"]) == 3

    rising = daily(600, fear_greed=np.full(600, 20.0), vix=np.full(600, 14.0))
    proof = backdrop.evidence(rising)
    tail = next(g for g in proof["groups"] if g["name"] == "tailwinds")
    assert tail["days"] == proof["days"] > 300 and tail["positive"] == 1.0 and tail["median"] > 0.03
    assert proof["separates"] is None                                            # nothing to compare it with


# ----------------------------------------------------------------------------- events
def test_calendar_times_follow_us_daylight_saving(tmp_path):
    path = tmp_path / "events.yaml"
    path.write_text("kinds:\n  fomc:\n    label: Fed\n    time: '14:00'\n    dates: [2026-01-28, 2026-07-29]\n"
                    "  cpi:\n    label: CPI\n    dates: ['2026-02-13']\n", encoding="utf-8")
    cal = events.load_calendar(path)
    utc = [datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") for t in cal["fomc"]["times_ms"]]
    assert utc == ["2026-01-28 19:00", "2026-07-29 18:00"]
    assert datetime.fromtimestamp(cal["cpi"]["times_ms"][0] / 1000, tz=timezone.utc).hour == 13   # 08:30 Eastern
    real = events.load_calendar()
    assert set(real) == {"fomc", "cpi", "jobs"} and all(len(entry["times_ms"]) > 20 for entry in real.values())


def test_options_expire_on_the_last_friday():
    stamps = events.options_expiries(date_to_ms("2026-01-01"), date_to_ms("2026-04-01"))
    days = [datetime.fromtimestamp(t / 1000, tz=timezone.utc) for t in stamps]
    assert [d.strftime("%Y-%m-%d %H:%M %a") for d in days] == ["2026-01-30 08:00 Fri", "2026-02-27 08:00 Fri",
                                                               "2026-03-27 08:00 Fri"]


def test_event_study_measures_the_size_of_the_move(panel):
    shaken = bars.HourPanel(panel.ts, panel.symbols, *(getattr(panel, f).copy() for f in bars.FIELDS))
    times = [int(panel.ts[24 * d + 13]) + 30 * 60_000 for d in range(10, 140, 10)]     # 13:30, every tenth day
    for k, t in enumerate(times):
        row = (t - panel.ts[0]) // HOUR
        jump = 1.04 if k % 2 == 0 else 1 / 1.04                                         # a 4% jump or drop in that hour
        shaken.close[row:] *= jump
        for name in ("open", "high", "low"):
            getattr(shaken, name)[row + 1:] *= jump                                     # ... that stays in the price
    found = events.study(shaken, times)
    assert found["events"] == 13 and set(found["windows"]) == {"1", "4", "24"}
    hour = found["windows"]["1"]
    assert hour["btc"]["times_normal"] > 4 and hour["alts"]["times_normal"] > 4
    assert 0.03 < hour["btc"]["typical_move"] < 0.05 and 0.4 < hour["btc"]["up_share"] < 0.6   # big, either way
    assert found["windows"]["24"]["btc"]["times_normal"] < hour["btc"]["times_normal"]
    assert events.study(panel, times[:3]) is None                                        # too few events to say anything
    quiet = events.study(panel, times)
    assert 0.5 < quiet["windows"]["1"]["btc"]["times_normal"] < 2


def test_upcoming_events_merge_the_calendar_with_this_weeks_feed():
    now = date_to_ms("2026-12-01")
    cal = {"fomc": {"label": "Fed rate decision", "times_ms": [date_to_ms("2026-10-28"), date_to_ms("2026-12-09") + 19 * HOUR]},
           "cpi": {"label": "CPI", "times_ms": [date_to_ms("2026-11-10")]}}
    feed = [
        {"title": "FOMC Statement", "country": "USD", "impact": "High", "time_ms": date_to_ms("2026-12-09") + 19 * HOUR},
        {"title": "Core PCE Price Index m/m", "country": "USD", "impact": "High", "time_ms": now + 3 * DAY,
         "forecast": "0.2%", "previous": "0.3%"},
        {"title": "CPI y/y", "country": "USD", "impact": "High", "time_ms": now + 2 * DAY},
        {"title": "FOMC Press Conference", "country": "USD", "impact": "High", "time_ms": date_to_ms("2026-12-09") + 19 * HOUR + 30 * 60_000},
        {"title": "Federal Budget Balance", "country": "USD", "impact": "High", "time_ms": date_to_ms("2026-12-09") + 19 * HOUR},
        {"title": "German CPI", "country": "EUR", "impact": "High", "time_ms": now + DAY},
        {"title": "Crude Oil Inventories", "country": "USD", "impact": "Low", "time_ms": now + DAY},
    ]
    ahead = events.upcoming(cal, now, feed=feed)
    assert [(e["kind"], e["source"]) for e in ahead] == [("cpi", "feed"), ("other", "feed"), ("fomc", "calendar"),
                                                         ("expiry", "calendar")]
    assert ahead[1]["label"] == "Core PCE Price Index m/m" and ahead[1]["forecast"] == "0.2%"
    assert events.outdated(cal, now) == ["CPI"]                                         # no CPI date ahead in the file
    assert events.upcoming(cal, now)[0]["kind"] == "fomc"


def test_event_summary(panel):
    cal = {"fomc": {"label": "Fed rate decision",
                    "times_ms": [int(panel.ts[24 * d + 19]) for d in range(5, 150, 12)] + [int(panel.ts[-1]) + 5 * DAY]}}
    out = events.summary(panel, cal, int(panel.ts[-1]) + HOUR)
    assert out["upcoming"][0]["kind"] in ("fomc", "expiry") and out["next_ms"] == out["upcoming"][0]["time_ms"]
    assert out["studies"]["fomc"]["events"] == 13 and out["studies"]["fomc"]["label"] == "Fed rate decision"
    assert out["outdated"] == []


# ----------------------------------------------------------------------------- HTTP API
@pytest.fixture()
def client(workspace, tmp_path, klines, monkeypatch):
    """The app with the desk pointed at the synthetic market instead of the network."""
    import time

    import yaml
    from fastapi.testclient import TestClient

    from crypto_compare.desk import feeds

    config = tmp_path / "desk.yaml"
    config.write_text(yaml.safe_dump({"desk": {**SETTINGS, "universe": [*FOLLOWERS, "NOISE"], "history_days": 800}}),
                      encoding="utf-8")
    monkeypatch.setenv("CC_CONFIG", str(config))
    import main
    from routes import desk_routes

    monkeypatch.setattr(desk_routes, "_cache", {})
    monkeypatch.setattr(desk_routes, "_topped_up", {"at": 0.0})
    monkeypatch.setattr(feeds, "klines", fake_fetch(klines))
    points = [(START + k * DAY, 50.0 + k % 7) for k in range(150)]
    monkeypatch.setattr(desk_routes, "SOURCES", {"fear_greed": lambda start: points,
                                                 "dollar": lambda start: (_ for _ in ()).throw(feeds.FeedError("down"))})

    def offline(*args, **kwargs):
        raise feeds.FeedError("offline")

    for name in ("open_interest_history", "long_short_ratio", "calendar_week"):
        monkeypatch.setattr(feeds, name, offline)
    monkeypatch.setattr(feeds, "market_share", lambda: {"btc_dominance": 55.2, "eth_dominance": 12.0,
                                                        "market_cap_change_24h": -1.0})
    with TestClient(main.app) as test_client:
        test_client.wait = lambda job_id: _wait(test_client, job_id, time)
        yield test_client


def _wait(client, job_id, time, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/research/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish in time")


def test_desk_api_from_set_up_to_read_outs(client):
    assert client.get("/api/desk/forecast").json()["status"] == "untrained"
    assert client.get("/api/desk/backdrop").status_code == 409            # nothing downloaded yet
    assert client.get("/api/desk/events").status_code == 409

    started = client.post("/api/desk/train")
    assert started.status_code == 202 and started.json()["kind"] == "desk"
    job = client.wait(started.json()["id"])
    assert job["status"] == "completed", job
    assert job["result"]["symbols"] == SYMBOLS and job["result"]["horizons"] == [1] and job["result"]["edges"]["1"] >= 2
    assert any("following BTC, ETH" in line["message"] for line in job["logs"])

    out = client.get("/api/desk/forecast").json()
    assert out["status"] == "ready" and out["symbols"] == SYMBOLS and out["cost_bps"] == 5
    assert out["validation"]["1"]["auc"] > 0.7 and len(out["validation"]["1"]["buckets"]) == 10
    assert len(out["forecasts"]) == len(SYMBOLS) and out["as_of_ms"] == START + HOURS * HOUR
    assert all(0 < f["horizons"]["1"]["p_up"] < 1 for f in out["forecasts"])
    assert out["record"]["1"]["scored"] == 0 and out["record"]["1"]["forecasts"] == len(SYMBOLS)   # trained a moment ago

    backdrop_out = client.get("/api/desk/backdrop").json()
    assert backdrop_out["verdict"] in ("tailwinds", "mixed", "headwinds") and backdrop_out["coins"] == 5
    assert {g["key"] for g in backdrop_out["gauges"]} >= {"breadth", "fear_greed"}
    assert backdrop_out["unavailable"] == ["Yahoo Finance"]               # a dead source is named, not fatal
    assert [c["key"] for c in backdrop_out["context"]] == ["dominance"]

    events_out = client.get("/api/desk/events").json()
    assert events_out["feed_available"] is False and events_out["upcoming"]
    assert {e["kind"] for e in events_out["upcoming"]} <= {"fomc", "cpi", "jobs", "expiry"}
    assert "fomc" in events_out["studies"] or "expiry" in events_out["studies"] or events_out["studies"] == {}


def test_desk_leaves_out_coins_without_enough_history(client, monkeypatch, klines):
    from crypto_compare.desk import feeds

    short = {**klines, "FOLDUSDT": klines["FOLDUSDT"][-500:]}
    monkeypatch.setattr(feeds, "klines", fake_fetch(short))
    job = client.wait(client.post("/api/desk/train").json()["id"])
    assert job["status"] == "completed", job
    assert "FOLD" not in job["result"]["symbols"]
    assert any("too little history" in line["message"] and "FOLD" in line["message"] for line in job["logs"])



# ----------------------------------------------------------------------------- feeds (no network: the HTTP call is faked)
def test_kline_history_is_read_page_by_page(monkeypatch):
    from crypto_compare.desk import feeds

    rows = [[START + k * HOUR, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 0] for k in range(2500)]
    asked = []

    def fake_get(url, params=None, **kwargs):
        asked.append(params)
        if params["symbol"] == "GHOSTUSDT":
            return None
        return [r for r in rows if params["startTime"] <= r[0] <= params["endTime"]][:feeds.KLINE_PAGE]

    monkeypatch.setattr(feeds, "_get", fake_get)
    got = feeds.klines("BTCUSDT", "1h", START, START + 2400 * HOUR)
    assert len(got) == 2400 and got[0][0] == START and got[-1][0] == START + 2399 * HOUR      # the end is exclusive
    assert [p["startTime"] for p in asked] == [START, START + 999 * HOUR + 1, START + 1999 * HOUR + 1]   # just past the last bar
    assert feeds.klines("GHOSTUSDT", "1h", START, START + 10 * HOUR) is None


def test_calendar_feed_times_become_utc(monkeypatch):
    from crypto_compare.desk import feeds

    monkeypatch.setattr(feeds, "_get", lambda url, params=None, **kwargs: [
        {"title": "Non-Farm Employment Change", "country": "USD", "date": "2026-12-04T08:30:00-05:00", "impact": "High",
         "forecast": "", "previous": "150K"},
        {"title": "Broken", "country": "USD", "date": "soon", "impact": "Low"},
    ])
    feed = feeds.calendar_week()
    assert len(feed) == 1 and feed[0]["forecast"] is None and feed[0]["previous"] == "150K"
    assert datetime.fromtimestamp(feed[0]["time_ms"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") == "2026-12-04 13:30"
