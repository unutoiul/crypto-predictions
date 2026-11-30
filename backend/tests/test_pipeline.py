"""The four-step pipeline on a synthetic one-minute market with a planted follow-through.

Nothing here touches the network. The synthetic coins are

    BTC                the leader: a random walk with occasional jumps (the impacts)
    FOLA, FOLB, FOLC   repeat Bitcoin's minute moves six minutes later  -> a signal that pays
    SYNC               moves with Bitcoin in the same minute            -> nothing left to trade
    NOISE              an unrelated random walk

so every step has a known ground truth; with ``planted=False`` the followers are unrelated too.
"""
from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from crypto_compare import data_loader as dl
from crypto_compare.pipeline import (analysis, bars as pbars, builder, delay, events as pev, live, preview, stats,
                                     store, training)
from crypto_compare.utils import MS_PER_DAY, MS_PER_MINUTE, date_to_ms

START, END = "2024-01-01", "2024-02-29"
DAYS = 60
N = DAYS * 1440
START_MS = date_to_ms(START)
FOLLOWERS = ["FOLA", "FOLB", "FOLC"]
COINS = FOLLOWERS + ["SYNC", "NOISE"]
SYMBOLS = ["BTC"] + COINS
LAG = 6
TFS = ["5m", "15m"]
SETTINGS = {
    "leader": "BTC", "coins": COINS, "history_days": DAYS, "timeframes": TFS, "threshold": 2.5, "delay_minutes": 1,
    "cost_bps": 5, "min_train_days": 20, "test_days": 10, "seed": 42, "num_threads": 2,
    "model": {"n_estimators": 40, "learning_rate": 0.1, "num_leaves": 7, "min_data_in_leaf": 20},
    "ladder": {"stops": [0.5, 1], "targets": [0.5, 1, 2, 3], "holds": [3, 6], "weights": [0.5, 0.25, 0.25],
               "confidence": [0, 0.55], "min_trades": 30},
}
PERIOD = {"coins": COINS, "start": START, "end": END}


# --------------------------------------------------------------------------- synthetic market
def make_returns(planted: bool = True, seed: int = 5, last_jump: float = 0.0) -> dict[str, np.ndarray]:
    """One-minute log returns; ``last_jump`` adds a Bitcoin move to the final minute (a live impact)."""
    rng = np.random.default_rng(seed)

    def walk() -> np.ndarray:
        r = rng.normal(0.0, 0.0004, N)
        jumps = rng.random(N) < 0.005
        r[jumps] += rng.choice([-1.0, 1.0], int(jumps.sum())) * 0.006
        return r

    btc = walk()
    btc[-1] += last_jump
    lagged = np.concatenate([np.zeros(LAG), btc[:-LAG]])
    out = {"BTC": btc}
    for name in FOLLOWERS:
        out[name] = (0.9 * lagged if planted else walk()) + rng.normal(0.0, 0.0002, N)
    out["SYNC"] = 0.9 * btc + rng.normal(0.0, 0.0002, N)
    out["NOISE"] = walk()
    return out


def make_frames(returns: dict[str, np.ndarray], seed: int = 9) -> dict[str, pl.DataFrame]:
    rng = np.random.default_rng(seed)
    ts = START_MS + np.arange(N, dtype=np.int64) * MS_PER_MINUTE
    frames = {}
    for i, (sym, r) in enumerate(returns.items()):
        close = 100.0 * (i + 1) * np.exp(np.cumsum(r))
        open_ = np.concatenate([[100.0 * (i + 1)], close[:-1]])
        wiggle = np.abs(rng.normal(0.0, 0.0001, N))
        volume = rng.uniform(50_000, 150_000, N)
        frames[sym] = pl.DataFrame({
            "open_time": ts, "open": open_, "high": np.maximum(open_, close) * (1 + wiggle),
            "low": np.minimum(open_, close) * (1 - wiggle), "close": close, "volume": volume / close,
            "quote_volume": volume, "trades": rng.poisson(40, N).astype(np.int64) + 1,
        })
    return frames


def write_store(root, frames: dict[str, pl.DataFrame]) -> None:
    feb = date_to_ms("2024-02-01")
    for sym, df in frames.items():
        pair = f"{sym}USDT"
        for key, chunk in (("2024-01", df.filter(pl.col("open_time") < feb)), ("2024-02", df.filter(pl.col("open_time") >= feb))):
            if chunk.height:
                dl._write_month(root / pair, pair, key, [chunk])


def fake_fetch(frames: dict[str, pl.DataFrame], *, in_progress: bool = False, missing: tuple[str, ...] = ()):
    """Fake exchange: the last ``limit`` bars of a timeframe, built from the synthetic minutes."""
    def fetch(pair: str, interval: str, limit: int):
        sym = pair[:-4]
        if sym in missing or sym not in frames:
            return None
        step = pbars.TIMEFRAMES[interval] // 60            # the synthetic market is in minutes
        df = frames[sym]
        shaped = {c: df[c].to_numpy().reshape(-1, step) for c in ("open", "high", "low", "close", "quote_volume")}
        ts = df["open_time"].to_numpy().reshape(-1, step)[:, 0]
        rows = [[int(ts[k]), shaped["open"][k, 0], shaped["high"][k].max(), shaped["low"][k].min(),
                 shaped["close"][k, -1], 0.0, int(ts[k]) + step * MS_PER_MINUTE - 1, shaped["quote_volume"][k].sum(),
                 0, 0, 0, 0] for k in range(max(0, len(ts) - limit), len(ts))]
        if in_progress:
            last = rows[-1]
            rows.append([last[0] + step * MS_PER_MINUTE, last[4], last[4] * 2, last[4], last[4] * 2, 0.0,
                         last[0] + 2 * step * MS_PER_MINUTE - 1, 1.0, 0, 0, 0, 0])
        return rows

    return fetch


@pytest.fixture(scope="module", autouse=True)
def short_history_rules():
    """Sixty days cannot give sixty days of unseen trades; everything else about the bar stays."""
    before = stats.MIN_DAYS
    stats.MIN_DAYS = 10
    yield
    stats.MIN_DAYS = before


@pytest.fixture(scope="module")
def frames():
    return make_frames(make_returns())


@pytest.fixture(scope="module")
def minute_store(frames, tmp_path_factory):
    root = tmp_path_factory.mktemp("pipeline-data") / "binance_spot_1m"
    write_store(root, frames)
    return root


@pytest.fixture(scope="module")
def market(minute_store):
    return pbars.load_market(SYMBOLS, START, END, TFS, store=minute_store)


@pytest.fixture(scope="module")
def trained(minute_store, tmp_path_factory):
    """Study, training and one strategy on the planted market."""
    base = tmp_path_factory.mktemp("pipeline-reports")
    study = analysis.run(PERIOD, SETTINGS, base=base, data_store=minute_store)
    trained_doc = training.run(study["id"], {}, SETTINGS, base=base, data_store=minute_store)
    chosen = [{"timeframe": "5m", "pattern": "up_in_step"}, {"timeframe": "5m", "pattern": "down_in_step"},
              {"timeframe": "15m", "pattern": "up_lagging"}]
    strategy = builder.run(trained_doc["id"], {"patterns": chosen, "name": "followers"}, SETTINGS, base=base,
                           data_store=minute_store)
    return {"base": base, "study": study, "training": trained_doc, "strategy": strategy}


# --------------------------------------------------------------------------- bars
def test_minutes_become_bars_of_every_timeframe(market, frames):
    five, quarter = market.bars["5m"], market.bars["15m"]
    assert five.n_bars == N // 5 and quarter.n_bars == N // 15 and five.symbols == SYMBOLS
    assert market.minutes.n == N and market.start_ms == START_MS and market.end_ms == START_MS + N * MS_PER_MINUTE
    df, j, k = frames["FOLA"], SYMBOLS.index("FOLA"), 1234
    rows = slice(k * 5, k * 5 + 5)
    assert five.ts[k] == START_MS + k * 5 * MS_PER_MINUTE
    assert five.open[k, j] == pytest.approx(df["open"][k * 5])
    assert five.close[k, j] == pytest.approx(df["close"][k * 5 + 4])
    assert five.high[k, j] == pytest.approx(df["high"].to_numpy()[rows].max())
    assert five.low[k, j] == pytest.approx(df["low"].to_numpy()[rows].min())
    assert five.quote_volume[k, j] == pytest.approx(df["quote_volume"].to_numpy()[rows].sum())
    assert market.minutes.close[777, j] == pytest.approx(df["close"][777], rel=1e-6)   # the path is stored in 32 bits


def test_a_missing_minute_keeps_the_previous_close_and_only_whole_hours_are_used(tmp_path):
    n = 200                                                # three hours and twenty minutes
    ts = START_MS + np.arange(n, dtype=np.int64) * MS_PER_MINUTE
    price = 100.0 + np.arange(n) * 0.01
    full = pl.DataFrame({"open_time": ts, "open": price, "high": price + 0.02, "low": price - 0.02, "close": price,
                         "volume": np.ones(n), "quote_volume": np.full(n, 10.0), "trades": np.ones(n, dtype=np.int64)})
    root = tmp_path / "binance_spot_1m"
    dl._write_month(root / "BTCUSDT", "BTCUSDT", "2024-01", [full])
    holes = full.filter(pl.col("open_time") >= int(ts[35]))
    dl._write_month(root / "GAPUSDT", "GAPUSDT", "2024-01", [holes])   # listed thirty-five minutes late
    out = pbars.load_market(["BTC", "GAP"], START, START, ["5m", "15m"], store=root)
    assert out.minutes.n == 180 and out.bars["15m"].n_bars == 12 and out.bars["5m"].n_bars == 36
    assert out.base == "1m" and out.minutes.step_ms == MS_PER_MINUTE and out.minutes.steps("15m") == 15
    assert np.isnan(out.minutes.close[:35, 1]).all() and np.isfinite(out.minutes.close[35:, 1]).all()
    assert np.isnan(out.bars["5m"].close[:7, 1]).all()     # no bar before the listing
    assert np.isnan(out.bars["15m"].close[2, 1])           # nor one that the coin traded only part of
    assert np.isfinite(out.bars["15m"].close[3:, 1]).all()
    assert out.quality["GAP"]["minutes"] == 145 and out.quality["GAP"]["filled"] == 0
    assert list(pbars.TIMEFRAMES) == ["1s", "1m", "5m", "10m", "15m"] and pbars.step_ms("10m") == 600_000
    ten = pbars.load_market(["BTC"], START, START, ["10m"], store=root).bars["10m"]      # ten minutes: two five-minute bars
    assert ten.n_bars == 18 and ten.close[3, 0] == pytest.approx(price[39]) and ten.high[3, 0] == pytest.approx(price[39] + 0.02)
    with pytest.raises(ValueError, match="unknown timeframe"):
        pbars.load_market(["BTC"], START, START, ["1h"], store=root)

    gap = full.filter(~pl.col("open_time").is_in([int(ts[7]), int(ts[8])]))
    dl._write_month(root / "HOLEUSDT", "HOLEUSDT", "2024-01", [gap])
    out = pbars.load_market(["BTC", "HOLE"], START, START, ["5m"], store=root)
    assert out.minutes.close[7, 1] == out.minutes.close[8, 1] == pytest.approx(price[6])
    assert out.minutes.high[7, 1] == pytest.approx(price[6])           # a flat bar: nothing traded
    assert out.bars["5m"].quote_volume[1, 1] == pytest.approx(30.0)    # three of the five minutes traded
    assert out.quality["HOLE"]["filled"] == 2


def test_one_minute_bars_are_the_minutes_and_are_limited_to_a_year(minute_store, frames):
    one = pbars.load_market(SYMBOLS, START, "2024-01-10", ["1m"], store=minute_store).bars["1m"]
    j = SYMBOLS.index("FOLA")
    assert one.step_ms == MS_PER_MINUTE and one.n_bars == 10 * 1440
    assert np.allclose(one.close[:, j], frames["FOLA"]["close"].to_numpy()[:one.n_bars])
    minutes = pbars.load_market(SYMBOLS, START, "2024-01-10", ["1m"], store=minute_store).minutes
    found = pev.add_outcomes(pev.find(one, "BTC", 2.5), minutes, delay=1)
    assert found.n > 0 and np.isfinite(found.fwd[:-200]).all()
    i = 10                                                     # bars are counted from the entry: one bar on is a minute later
    assert found.entry_idx[i] == found.bar[i] + 1
    assert found.fwd[i, 0] == pytest.approx(np.log(float(minutes.close[found.bar[i] + 2, found.col[i]]) / found.entry[i]))
    year = analysis.clean_settings({**PERIOD, "start": "2022-01-01", "end": "2023-12-31", "timeframes": ["1m"]}, SETTINGS)
    assert year["timeframes"] == ["1m"]
    with pytest.raises(ValueError, match="1-minute bars"):
        analysis.clean_settings({**PERIOD, "start": "2021-01-01", "end": "2023-12-31", "timeframes": ["1m", "5m"]}, SETTINGS)
    assert analysis.clean_settings({**PERIOD, "start": "2022-01-01", "end": "2023-12-31", "timeframes": ["5m"]},
                                   SETTINGS)["timeframes"] == ["5m"]


def test_missing_data_is_reported_by_name(minute_store):
    with pytest.raises(dl.DataError, match="GHOST"):
        pbars.load_market(["BTC", "GHOST"], START, END, ["5m"], store=minute_store)
    with pytest.raises(ValueError, match="unknown timeframe"):
        pbars.load_market(["BTC"], START, END, ["7m"], store=minute_store)


def test_exchange_klines_become_bars_and_the_unfinished_bar_is_dropped(frames):
    fetch = fake_fetch(frames, in_progress=True, missing=("NOISE",))
    raw = {sym: fetch(f"{sym}USDT", "15m", 50) for sym in ("BTC", "FOLA", "NOISE")}
    raw["FOLA"] = [k for i, k in enumerate(raw["FOLA"]) if i != 20]           # one bar the coin did not print
    now_ms = START_MS + N * MS_PER_MINUTE + 5_000
    out = pbars.bars_from_klines(raw, "15m", now_ms)
    assert out.n_bars == 50 and out.symbols == ["BTC", "FOLA", "NOISE"]
    assert out.ts[-1] == START_MS + (N - 15) * MS_PER_MINUTE                   # the bar still forming is not there
    assert out.close[-1, 0] == pytest.approx(frames["BTC"]["close"][-1])
    assert np.isnan(out.close[:, 2]).all()                                    # unknown to the exchange
    assert out.close[20, 1] == out.close[19, 1] and out.quote_volume[20, 1] == 0.0
    with pytest.raises(ValueError):
        pbars.bars_from_klines({"BTC": []}, "15m", now_ms)


# --------------------------------------------------------------------------- events
def test_an_impact_is_a_bitcoin_move_beyond_the_threshold(market):
    bars = market.bars["5m"]
    found = pev.find(bars, "BTC", 2.5)
    move, score = pev.impact_scores(bars, "BTC")
    assert found.n > 2000 and 0.01 < found.impact_bars / found.usable_bars < 0.08
    assert (np.abs(score[found.bar]) >= 2.5).all() and (found.bar >= pev.WARMUP).all()
    assert (np.sign(score[found.bar]) == found.direction).all()
    assert np.allclose(found.lead_ret, move[found.bar])
    assert (found.col != bars.index("BTC")).all()
    assert (found.time_ms == bars.ts[found.bar] + 5 * MS_PER_MINUTE).all()
    assert (found.unit >= pev.MIN_UNIT).all() and found.features.shape == (found.n, len(pev.FEATURES))
    stricter = pev.find(bars, "BTC", 4.0)
    assert 0 < stricter.n < found.n
    assert (np.abs(stricter.features[:, pev.FEATURES.index("impact_size")]) >= 4.0).all()


def test_inputs_never_use_what_happens_after_the_bar_closes(market):
    bars = market.bars["5m"]
    cut = bars.n_bars - 3000
    rng = np.random.default_rng(1)
    changed = pbars.Bars(bars.timeframe, bars.ts, bars.symbols,
                         *(np.where(np.arange(bars.n_bars)[:, None] > cut,
                                    getattr(bars, name) * rng.uniform(0.5, 2.0, getattr(bars, name).shape),
                                    getattr(bars, name)) for name in pbars.FIELDS))
    before, after = pev.find(bars, "BTC", 2.5), pev.find(changed, "BTC", 2.5)
    old, new = before.bar <= cut, after.bar <= cut
    assert old.sum() > 1000 and old.sum() == new.sum()
    assert np.array_equal(before.bar[old], after.bar[new]) and np.array_equal(before.col[old], after.col[new])
    assert np.allclose(before.features[old], after.features[new])
    assert np.array_equal(before.patterns[old], after.patterns[new])
    assert np.allclose(before.unit[old], after.unit[new])
    assert not np.allclose(before.features[~old][:50], after.features[~new][:50])   # the change did reach later bars


def test_the_entry_is_a_minute_after_the_close_and_the_outcome_starts_there(market):
    found = pev.add_outcomes(pev.find(market.bars["5m"], "BTC", 2.5), market.minutes, delay=1)
    close = market.minutes.close
    i = 100
    start = (found.bar[i] + 1) * 5                       # first minute of the next bar; its close is the entry
    assert found.entry_idx[i] == start
    assert found.entry[i] == pytest.approx(float(close[start, found.col[i]]))
    for k, horizon in enumerate(pev.HORIZONS):
        last = start + horizon * 5                        # held `horizon` bars from the entry, as the builder holds a trade
        assert found.fwd[i, k] == pytest.approx(np.log(float(close[last, found.col[i]]) / found.entry[i]), abs=1e-9)
    ref = pev.HORIZONS.index(pev.REF_HORIZON)
    known = np.isfinite(found.fwd[:, ref])
    assert np.array_equal(found.follow[known], (found.fwd[known, ref] * found.direction[known] > 0).astype(float))
    assert np.isfinite(found.follow[found.bar + 2 + pev.REF_HORIZON < market.bars["5m"].n_bars]).all()
    at_close = pev.add_outcomes(pev.find(market.bars["5m"], "BTC", 2.5), market.minutes, delay=0)
    assert at_close.entry_idx[i] == start - 1
    # the outcome is known the entry delay and twelve bars after the bar closed: what a model may be trained on
    assert training.outcome_wait_ms("5m", 60) == (1 + 12 * 5) * MS_PER_MINUTE
    assert found.time_ms[i] + training.outcome_wait_ms("5m", 60) == START_MS + (start + 12 * 5 + 1) * MS_PER_MINUTE

    # the first minutes after the bar closed are read from the close itself, whatever the entry delay
    for k, minutes_on in enumerate(pev.FAST_MINUTES):
        expected = np.log(float(close[start - 1 + minutes_on, found.col[i]]) / float(close[start - 1, found.col[i]]))
        assert found.after[i, k] == pytest.approx(expected, abs=1e-9)
    assert np.array_equal(found.after, at_close.after, equal_nan=True)
    assert found.after[i, 0] == pytest.approx(np.log(found.entry[i] / at_close.entry[i]), abs=1e-9)   # the minute a late entry misses

    # data that stops six bars after this case's entry: the outcome twelve bars on is not known yet
    cut = start + 6 * 5 + 1
    short = pbars.Minutes(market.minutes.start_ms, market.minutes.symbols, market.minutes.high[:cut],
                          market.minutes.low[:cut], market.minutes.close[:cut])
    early = pev.add_outcomes(pev.find(market.bars["5m"], "BTC", 2.5), short, delay=1)
    assert np.isfinite(early.fwd[i, :3]).all() and np.isnan(early.fwd[i, 3:]).all() and np.isnan(early.follow[i])
    after = early.bar > found.bar[i] + 6
    assert np.isnan(early.entry[after]).all() and np.isnan(early.follow[after]).all() and np.isnan(early.after[after]).all()
    done = found.bar + pev.REF_HORIZON <= found.bar[i] + 6           # cases whose twelve bars had already passed
    assert done.sum() > 20 and np.array_equal(early.follow[done], found.follow[done])


def test_every_case_has_one_response_pattern_on_its_own_side(market):
    found = pev.find(market.bars["5m"], "BTC", 2.5)
    keys = pev.PATTERN_KEYS
    base = {side: [keys.index(f"{side}_{name}") for name in pev.BASE_PATTERNS] for side in ("up", "down")}
    up = found.direction > 0
    assert (found.patterns[up][:, base["up"]].sum(axis=1) == 1).all()
    assert (found.patterns[~up][:, base["down"]].sum(axis=1) == 1).all()
    assert not found.patterns[up][:, [i for i, key in enumerate(keys) if key.startswith("down_")]].any()
    coin_move, lead = (found.features[:, pev.FEATURES.index(name)] for name in ("coin_move", "lead"))
    assert np.array_equal(found.patterns[:, keys.index("up_opposite")], up & (coin_move <= -0.5))
    assert np.array_equal(found.patterns[:, keys.index("down_lagging")], ~up & (coin_move > -0.5) & (lead <= -1.0))
    sync = found.col == SYMBOLS.index("SYNC")             # the coin that always moves with Bitcoin never goes against it
    assert not found.patterns[sync, keys.index("up_opposite")].any()
    assert found.patterns[sync & up, keys.index("up_in_step")].mean() > 0.6     # within one typical deviation: two in three
    follower = found.col == SYMBOLS.index("FOLA")         # its answer comes later: in the impact bar it does anything
    assert 0.15 < found.patterns[follower & up, keys.index("up_opposite")].mean() < 0.5
    assert set(pev.pattern_labels()) == set(keys) and set(pev.feature_labels()) == set(pev.FEATURES)


# --------------------------------------------------------------------------- statistics
def test_trades_of_one_day_count_as_one_observation():
    rng = np.random.default_rng(2)
    daily = rng.normal(0.002, 0.01, 200)
    alone = stats.clustered_t(daily, np.arange(200))
    copies = stats.clustered_t(np.repeat(daily, 10), np.repeat(np.arange(200), 10))
    assert copies == pytest.approx(alone, rel=0.05)       # ten copies a day are not ten times the evidence
    naive = np.repeat(daily, 10).mean() / (np.repeat(daily, 10).std() / np.sqrt(2000))
    assert naive > 2.5 * alone
    assert stats.clustered_t(np.array([1.0, 2.0]), np.array([0, 1])) == 0.0


def test_isotonic_makes_rates_rise_with_the_probability():
    values, weights = np.array([0.5, 0.4, 0.6, 0.55, 0.7]), np.array([1.0, 1.0, 2.0, 2.0, 1.0])
    out = stats.isotonic(values, weights)
    assert (np.diff(out) >= 0).all() and len(out) == 5
    assert np.average(out, weights=weights) == pytest.approx(np.average(values, weights=weights))
    assert np.allclose(out, [0.45, 0.45, 0.575, 0.575, 0.7])


def test_the_edge_rule_wants_profit_with_room_reliably_and_in_most_months():
    rng = np.random.default_rng(3)
    when = START_MS + np.arange(2000) * (MS_PER_DAY // 20)            # twenty trades a day for a hundred days
    fold = (np.arange(2000) // 200).astype(np.int64)
    good = stats.trade_summary(rng.normal(0.003, 0.01, 2000), when, fold, cost=0.001)
    assert good["edge"] and good["t_stat"] > 3 and good["months"] == 10 and good["months_positive"] >= 0.6
    thin = stats.trade_summary(rng.normal(0.0002, 0.0005, 2000), when, fold, cost=0.001)
    assert thin["t_stat"] > 3 and not thin["edge"]                    # reliable, but less than half the cost
    noise = stats.trade_summary(rng.normal(0.0, 0.01, 2000), when, fold, cost=0.001)
    assert not noise["edge"]
    assert stats.trade_summary(np.array([]), np.array([]), np.array([]), cost=0.001)["n"] == 0


# --------------------------------------------------------------------------- training
def test_test_windows_follow_the_first_training_span():
    windows = training.fold_windows(START_MS, START_MS + 64 * MS_PER_DAY, min_train_days=20, test_days=10)
    assert windows[0] == (START_MS + 20 * MS_PER_DAY, START_MS + 30 * MS_PER_DAY)
    assert all(a[1] == b[0] for a, b in zip(windows, windows[1:]))
    assert len(windows) == 4 and windows[-1][1] == START_MS + 64 * MS_PER_DAY   # the four-day stub joined the last month
    assert training.fold_windows(START_MS, START_MS + 10 * MS_PER_DAY, min_train_days=20, test_days=10) == []


def test_a_window_is_scored_by_a_model_that_only_knew_earlier_outcomes(market, monkeypatch):
    found = pev.add_outcomes(pev.find(market.bars["5m"], "BTC", 2.5), market.minutes, delay=1)
    windows = training.fold_windows(market.start_ms, market.end_ms, min_train_days=20, test_days=10)
    seen = []

    class Spy(training.BinaryModel):
        def fit(self, features, labels):
            seen.append(len(labels))
            return super().fit(features, labels)

    monkeypatch.setattr(training, "BinaryModel", Spy)
    p, fold = training.walk_forward(found, windows, SETTINGS)
    wait = training.outcome_wait_ms("5m")
    expected = [int((np.isfinite(found.follow) & (found.time_ms + wait <= lo)).sum()) for lo, _ in windows]
    assert seen == expected and seen == sorted(seen)
    assert np.isnan(p[found.time_ms < windows[0][0]]).all() and (fold[found.time_ms < windows[0][0]] == -1).all()
    inside = found.time_ms >= windows[0][0]
    assert np.isfinite(p[inside]).all() and set(fold[inside]) == {0, 1, 2, 3}


def test_the_study_measures_how_each_coin_answers(trained):
    study = trained["study"]
    assert store.valid_id("analysis", study["id"]) and study["settings"]["timeframes"] == TFS
    five = study["timeframes"]["5m"]
    ref = five["horizons"].index(five["ref_horizon"])
    assert five["impacts"]["up"] > 100 and five["impacts"]["down"] > 100
    for name in FOLLOWERS:                                 # nothing in the impact bar, all of it afterwards
        up = five["coins"][name]["up"]
        assert abs(up["capture"]) < 0.2 and up["moves"][ref] > 0.002 and up["follow_rates"][ref] > 0.8
        assert five["coins"][name]["down"]["moves"][ref] > 0.002          # measured in Bitcoin's direction
        assert up["t_stats"][ref] > 5
    assert 0.8 < five["coins"]["SYNC"]["up"]["capture"] < 1.0 and abs(five["coins"]["SYNC"]["up"]["moves"][ref]) < 0.001
    assert abs(five["coins"]["NOISE"]["up"]["capture"]) < 0.15
    assert five["coins"]["SYNC"]["corr"] > 0.9 and abs(five["coins"]["NOISE"]["corr"]) < 0.05
    assert five["coins"]["FOLA"]["lag_corr"] > 0.5 > abs(five["coins"]["SYNC"]["lag_corr"])
    # how fast the coins follow: the followers answer two to six minutes after the bar closed, SYNC inside it
    fast = five["fast"]
    assert fast["seconds"] == [60, 120, 180, 300] and set(fast["responses"]) == set(pev.BASE_PATTERNS)
    assert sum(group["n"] for group in fast["responses"].values()) == fast["all"]["n"] == five["events"]
    late = five["coins"]["FOLA"]["fast"]
    assert abs(late["moves"][0]) < 0.0003 < late["moves"][1] < late["moves"][2] < late["moves"][3]
    assert late["moves"][3] > 0.003 and late["t_stats"][3] > 5 and abs(late["same_bar"]) < 0.001
    same = five["coins"]["SYNC"]["fast"]
    assert same["same_bar"] > 0.004 and max(abs(move) for move in same["moves"]) < 0.0003
    assert same["same_bar"] == pytest.approx(0.9 * same["leader_same_bar"], rel=0.1)
    assert study["settings"]["delay_seconds"] == 60 and study["summary"]["delay_seconds"] == 60
    clear = [f for f in study["findings"] if f["strength"] == "clear"]
    assert clear and {f["coin"] for f in clear} <= set(FOLLOWERS) and clear[0]["kind"] == "continues"
    assert "the same way as Bitcoin" in clear[0]["text"] and study["summary"]["headline"] == clear[0]["text"]
    assert store.listing("analysis", trained["base"])[0]["id"] == study["id"]


def test_the_study_finds_which_coins_follow_bitcoin_late(tmp_path):
    """The paper's tests, minute by minute, on coins that answer Bitcoin at once, half late and mostly late."""
    rng = np.random.default_rng(11)
    btc = make_returns(planted=False, seed=31)["BTC"]
    minute_later = np.concatenate([[0.0], btc[:-1]])
    recipe = {"SLOW": (0.2, 0.6, 0.3), "LATE": (0.4, 0.5, 1.0), "HALF": (0.8, 0.1, 10.0), "SYNC": (0.9, 0.0, 40.0)}
    returns = {"BTC": btc, **{name: at_once * btc + late * minute_later + rng.normal(0.0, 0.0002, N)
                              for name, (at_once, late, _) in recipe.items()}}
    frames = make_frames(returns)
    for name, (_, _, per_minute) in recipe.items():          # the later a coin follows, the less it is traded
        frames[name] = frames[name].with_columns(pl.Series("trades", rng.poisson(per_minute, N).astype(np.int64)))
    root = tmp_path / "binance_spot_1m"
    write_store(root, frames)
    market = pbars.load_market(list(returns), START, END, ["5m"], store=root)
    found = delay.structure(market, "BTC", START, END, store=root)
    assert found["lags"] == list(range(-5, 6)) and set(found["coins"]) == set(recipe)
    at = found["lags"].index(0)
    late, sync = found["coins"]["LATE"], found["coins"]["SYNC"]
    assert late["xcorr"][at + 1] > 0.6 > late["xcorr"][at] > 0.4               # most of it a minute later
    assert abs(late["xcorr"][at - 1]) < 0.05 and abs(late["xcorr"][at + 2]) < 0.05   # nothing before, nothing after that
    assert sync["xcorr"][at] > 0.9 and max(abs(v) for i, v in enumerate(sync["xcorr"]) if i != at) < 0.05
    assert late["isi"] == pytest.approx(late["xcorr"][at] - sum(late["xcorr"][at + 1:]) / 5)
    assert found["coins"]["SLOW"]["isi"] < late["isi"] < found["coins"]["HALF"]["isi"] < sync["isi"]
    assert late["late_share"] > 0.5 and sync["late_share"] < 0.1 and found["late"] == ["SLOW", "LATE"]
    assert not found["coins"]["HALF"]["late"]                  # a tenth of its following comes later: below the bar
    # Bitcoin's last minute predicts the late coin, by half of Bitcoin's move; nothing predicts Bitcoin
    assert late["follows"]["significant"] and late["follows"]["f"] > 1000 and late["pass_through"] == pytest.approx(0.5, abs=0.03)
    assert sync["follows"]["f"] < 10 and abs(sync["pass_through"]) < 0.02
    assert all(found["coins"][name]["leads"]["f"] < 10 for name in recipe)
    # the less a coin is traded, the later it follows (H2)
    assert late["trades"] == pytest.approx(N, rel=0.05) and late["trades_per_day"] == pytest.approx(1440, rel=0.05)
    assert 0.6 < late["active_share"] < 0.66 and sync["active_share"] > 0.99
    test = found["liquidity"]
    assert test["n"] == 4 and test["r"] > 0.9 and test["p"] < 0.05 and test["supported"]
    assert delay.liquidity_test([0.5, 0.6], [100, 200]) is None       # two coins say nothing

    study = analysis.run({"coins": list(recipe), "start": START, "end": END, "timeframes": ["5m"]}, SETTINGS,
                         base=tmp_path, data_store=root)
    assert study["delay"]["late"] == ["SLOW", "LATE"] and study["summary"]["late_coins"] == ["SLOW", "LATE"]
    # the same delay seen from the impacts: the late coin makes its move in the minute after the bar closed
    first_minute = study["timeframes"]["5m"]["coins"]["LATE"]["fast"]["moves"][0]
    assert first_minute > 0.0003 > abs(study["timeframes"]["5m"]["coins"]["SYNC"]["fast"]["moves"][0])


def test_a_planted_follow_through_is_found_and_ranked_first(trained):
    doc, base = trained["training"], trained["base"]
    assert doc["analysis_id"] == trained["study"]["id"] and doc["settings"]["cost_bps"] == 5
    five = doc["timeframes"]["5m"]
    rows = {row["key"]: row for row in five["patterns"]}
    assert rows["up_in_step"]["side"] == "buy" and rows["down_in_step"]["side"] == "sell"
    for key in ("up_in_step", "down_in_step"):
        assert rows[key]["oos"]["edge"] and rows[key]["oos"]["net"] > 0.001 and rows[key]["hit_rate"] > 0.6
        assert rows[key]["oos"]["months_positive"] == 1.0 and len(rows[key]["by_month"]) == 4
        assert rows[key]["by_coin"]["FOLA"]["net"] > rows[key]["by_coin"]["NOISE"]["net"]
    assert five["patterns"][0]["oos"]["edge"] and doc["ranking"][0]["edge"] and doc["summary"]["edges"] >= 2
    assert doc["summary"]["best"]["edge"] and doc["summary"]["patterns"] == 2 * len(pev.PATTERN_KEYS)
    assert five["auc"] > 0.6 and five["scored"] > 1000 and five["follow_rate"] > 0.6
    groups = five["groups"]
    assert groups[-1]["up_rate"] > 0.7 > 0.3 > groups[0]["up_rate"]       # the percentages mean something here
    assert groups[-1]["side"] == "buy" and groups[0]["side"] == "sell" and groups[-1]["edge"] and groups[0]["edge"]
    rates = five["calibration"]["rate"]
    assert rates == sorted(rates) and float(training.calibrated(0.99, five["calibration"])) == pytest.approx(rates[-1])
    assert sum(item["share"] for item in five["importance"]) == pytest.approx(1.0)
    assert five["importance"][0]["label"] != five["importance"][0]["name"]
    quarter = {row["key"]: row for row in doc["timeframes"]["15m"]["patterns"]}
    assert quarter["up_lagging"]["side"] == "buy" and quarter["up_lagging"]["oos"]["net"] > 0.001
    folder = store.folder("training", doc["id"], base)
    assert (folder / "models" / "5m.json").exists() and (folder / "models" / "15m.json").exists()
    cases = training.load_cases(doc["id"], "5m", base)
    assert len(cases["p_up"]) == five["events"] and np.isfinite(cases["p_up"]).sum() >= five["scored"]
    assert set(np.unique(cases["fold"])) == {-1, 0, 1, 2, 3}


def test_noise_shows_no_pattern_and_no_skill(tmp_path):
    root = tmp_path / "binance_spot_1m"
    write_store(root, make_frames(make_returns(planted=False, seed=21)))
    study = analysis.run(PERIOD, {**SETTINGS, "timeframes": ["5m"]}, base=tmp_path, data_store=root)
    assert not [f for f in study["findings"] if f["strength"] == "clear"]
    assert study["summary"]["headline"].startswith("No coin moved reliably")
    doc = training.run(study["id"], {}, SETTINGS, base=tmp_path, data_store=root)
    five = doc["timeframes"]["5m"]
    assert 0.44 < five["auc"] < 0.56 and doc["summary"]["edges"] == 0
    assert not any(group["edge"] for group in five["groups"])
    strategy = builder.run(doc["id"], {"patterns": [{"timeframe": "5m", "pattern": "up_in_step"}]}, SETTINGS,
                           base=tmp_path, data_store=root)
    item = strategy["items"][0]
    assert item["status"] == "ok" and not item["edge"] and strategy["summary"]["edges"] == 0


def test_training_needs_a_study_and_enough_history(minute_store, tmp_path):
    with pytest.raises(ValueError, match="study was not found"):
        training.run("a-20240101-000000", {}, SETTINGS, base=tmp_path, data_store=minute_store)
    study = analysis.run(PERIOD, {**SETTINGS, "timeframes": ["5m"]}, base=tmp_path, data_store=minute_store)
    days5 = analysis.run({**PERIOD, "end": "2024-01-05"}, {**SETTINGS, "timeframes": ["5m"]}, base=tmp_path, data_store=minute_store)
    with pytest.raises(ValueError, match="shorter than the first training span"):
        training.run(days5["id"], {}, SETTINGS, base=tmp_path, data_store=minute_store)
    days12 = analysis.run({**PERIOD, "end": "2024-01-12"}, {**SETTINGS, "timeframes": ["5m"]}, base=tmp_path, data_store=minute_store)
    with pytest.raises(ValueError, match="too little history"):
        training.run(days12["id"], {}, SETTINGS, base=tmp_path, data_store=minute_store)
    assert store.listing("training", tmp_path) == []       # nothing half-finished is left behind
    assert not list((store.root(tmp_path) / "trainings").glob("*"))
    # a history too short for months is tested week by week, as the paper tests its one-month periods
    assert training.test_plan(START_MS, START_MS + 60 * MS_PER_DAY, SETTINGS) == {
        "min_train_days": 20, "test_days": 10, "min_days": stats.MIN_DAYS}
    weekly = training.test_plan(START_MS, START_MS + 30 * MS_PER_DAY, {"min_train_days": 120, "test_days": 30})
    assert weekly == {"min_train_days": 12, "test_days": 7, "min_days": 10}
    doc = training.run(study["id"], {}, {**SETTINGS, "min_train_days": 120, "test_days": 30}, base=tmp_path,
                       data_store=minute_store)
    assert doc["settings"]["test_days"] == 7 and doc["settings"]["min_train_days"] == 24 and doc["data"]["test_months"] == 5
    assert doc["rules"]["min_days"] == doc["settings"]["min_days"] == stats.MIN_DAYS and doc["summary"]["test_days"] == 7
    assert doc["summary"]["edges"] >= 2                    # the planted follow-through is found week by week too
    store.delete("training", doc["id"], tmp_path)
    for bad in ({**PERIOD, "coins": ["BTC"]}, {**PERIOD, "end": START}, {**PERIOD, "threshold": 0.5},
                {**PERIOD, "timeframes": ["2h"]}, {**PERIOD, "timeframes": ["1h"]}, {**PERIOD, "delay_minutes": 5},
                {**PERIOD, "delay_seconds": 30}):               # half a minute cannot be entered on a path of minutes
        with pytest.raises(ValueError):
            analysis.clean_settings(bad, SETTINGS)


def test_the_entry_delay_is_chosen_in_the_study_and_kept_by_every_step(minute_store, tmp_path):
    """A study that enters at the close of the bar: training, the strategy and the live read-out enter there too."""
    assert analysis.clean_settings(PERIOD, SETTINGS)["delay_seconds"] == 60                  # the configured one
    assert analysis.clean_settings({**PERIOD, "delay_minutes": 2}, SETTINGS)["delay_seconds"] == 120   # as older callers say it
    at_close = {**PERIOD, "timeframes": ["5m"], "delay_seconds": 0}
    assert analysis.clean_settings(at_close, SETTINGS)["delay_seconds"] == 0
    study = analysis.run(at_close, SETTINGS, base=tmp_path, data_store=minute_store)
    later = analysis.run({**at_close, "delay_seconds": 60}, SETTINGS, base=tmp_path, data_store=minute_store)
    assert study["settings"]["delay_seconds"] == 0 and study["summary"]["delay_seconds"] == 0
    # the first minutes after the close do not depend on the entry; the move from the entry does
    quick, slow = (doc["timeframes"]["5m"]["coins"]["FOLA"] for doc in (study, later))
    assert quick["fast"] == slow["fast"] and quick["up"]["moves"] != slow["up"]["moves"]
    doc = training.run(study["id"], {}, SETTINGS, base=tmp_path, data_store=minute_store)
    assert doc["settings"]["delay_seconds"] == 0 and doc["summary"]["delay_seconds"] == 0
    cases = training.load_cases(doc["id"], "5m", tmp_path)
    assert ((cases["entry_idx"] + 1) % 5 == 0).all()                    # the last minute of the impact bar
    strategy = builder.run(doc["id"], {"patterns": [{"timeframe": "5m", "pattern": "up_in_step"}]}, SETTINGS,
                           base=tmp_path, data_store=minute_store)
    assert strategy["settings"]["delay_seconds"] == 0 and strategy["summary"]["delay_seconds"] == 0
    assert strategy["settings"]["base"] == "1m"
    assert strategy["items"][0]["status"] == "ok" and strategy["summary"]["threshold"] == 2.5


# --------------------------------------------------------------------------- before a study: what a threshold gives
def test_the_preview_counts_what_the_study_and_training_go_on_to_find(minute_store, market, trained):
    seen = preview.impacts(analysis.clean_settings(PERIOD, SETTINGS), SETTINGS, data_store=minute_store)
    grid = seen["grid"]
    assert grid[0] == 1.0 and grid[-1] == 10.0 and grid[15] == 2.5 and seen["coins"] == len(COINS)
    assert seen["test_months"] == trained["training"]["data"]["test_months"]
    assert seen["rules"] == {"min_train_cases": training.MIN_TRAIN_CASES, "min_days": stats.MIN_DAYS}
    at = grid.index(SETTINGS["threshold"])
    for tf in TFS:
        info, study = seen["timeframes"][tf], trained["study"]["timeframes"][tf]
        # the same impacts, whatever threshold the study is then run with
        assert info["impacts"][at] == study["impacts"]["up"] + study["impacts"]["down"]
        assert info["impacts"][grid.index(4.0)] == pev.find(market.bars[tf], "BTC", 4.0).impact_bars
        assert info["bars"] == study["usable_bars"] and info["typical_move"] == pytest.approx(study["leader_typical_move"])
        assert all(a >= b for a, b in zip(info["impacts"], info["impacts"][1:]))     # stricter never gives more
        # training scores every coin at the impacts of the months that had a model: the same count, from Bitcoin alone
        assert info["scored_cases"][at] == pytest.approx(trained["training"]["timeframes"][tf]["scored"], rel=0.02)
        assert 0 < info["scored_days"][at] <= DAYS - SETTINGS["min_train_days"]
        assert info["scored_cases"][-1] <= info["scored_cases"][at] and info["scored_days"][-1] <= info["scored_days"][at]
    # 15-minute bars give too few early cases for the first test month, so fewer are scored than there are
    quarter = seen["timeframes"]["15m"]
    assert quarter["scored_cases"][at] < len(COINS) * quarter["impacts"][at] * 0.6

    # four days: the 15-minute bars do not cover the warm-up, and no month can be tested
    short = preview.impacts(analysis.clean_settings({**PERIOD, "end": "2024-01-04"}, SETTINGS), SETTINGS,
                            data_store=minute_store)
    assert short["timeframes"]["15m"] == {"too_short": True, "bars": 384, "bars_needed": pev.WARMUP + analysis.MIN_EVENT_BARS}
    assert short["test_months"] == 0 and short["timeframes"]["5m"]["impacts"][at] > 0
    assert not any(short["timeframes"]["5m"]["scored_cases"])


def test_the_preview_is_served_before_any_study_exists(client):
    asked = {"coins": ",".join(COINS), "start": START, "end": END}
    seen = client.get("/api/pipeline/impacts", params={**asked, "timeframes": "5m"})
    assert seen.status_code == 200 and list(seen.json()["timeframes"]) == ["5m"]
    assert len(seen.json()["timeframes"]["5m"]["impacts"]) == len(seen.json()["grid"]) == 91
    assert list(client.get("/api/pipeline/impacts", params=asked).json()["timeframes"]) == TFS      # the usual ones
    assert client.get("/api/pipeline/impacts", params={**asked, "coins": "BTC"}).status_code == 400
    assert client.get("/api/pipeline/impacts", params={**asked, "timeframes": "2h"}).status_code == 400
    nothing = client.get("/api/pipeline/impacts", params={**asked, "start": "2030-01-01", "end": "2030-02-01"})
    assert nothing.status_code == 409 and "BTC" in nothing.json()["detail"]


# --------------------------------------------------------------------------- the strategy builder
W = (0.5, 0.25, 0.25)


def trade(t1, t2, t3, t_stop, t_even=builder.INF, held=0.3, breakeven=False, limit=100):
    return builder._trade(t1, t2, t3, t_stop, t_even, held, 2.0, 1.0, 2.0, 4.0, *W, breakeven, limit)


def test_a_trade_fills_targets_in_order_until_the_stop_or_the_clock():
    inf = builder.INF
    assert trade(5, 20, 60, inf) == (pytest.approx(2.0), builder.TP1 | builder.TP2 | builder.TP3, 60)
    result, flags, minutes = trade(5, 20, inf, 30)         # two targets, then the rest is stopped
    assert result == pytest.approx(0.5 * 1 + 0.25 * 2 - 0.25 * 2) and minutes == 30
    assert flags == builder.TP1 | builder.TP2 | builder.STOPPED
    assert trade(inf, inf, inf, 12) == (-2.0, builder.STOPPED, 12)
    assert trade(inf, inf, inf, inf) == (0.3, builder.TIMED, 100)
    result, flags, minutes = trade(40, inf, inf, inf)      # one target, the rest closed when the time is up
    assert result == pytest.approx(0.5 * 1 + 0.5 * 0.3) and flags == builder.TP1 | builder.TIMED and minutes == 100


def test_a_stop_and_a_target_in_the_same_minute_count_as_the_stop():
    assert trade(7, builder.INF, builder.INF, 7) == (-2.0, builder.STOPPED, 7)
    assert trade(6, builder.INF, builder.INF, 7)[1] & builder.TP1


def test_the_stop_moves_to_the_entry_after_the_first_target():
    result, flags, minutes = trade(5, 10, builder.INF, 30, t_even=8, breakeven=True)
    assert result == pytest.approx(0.5) and flags == builder.TP1 | builder.EVEN and minutes == 8
    result, flags, _ = trade(5, 10, builder.INF, 30, t_even=15, breakeven=True)    # second target first, then back to entry
    assert result == pytest.approx(0.5 + 0.5) and flags == builder.TP1 | builder.TP2 | builder.EVEN
    assert trade(5, 10, builder.INF, 30, t_even=8, breakeven=False)[0] == pytest.approx(0.5 + 0.5 - 0.5)


def test_what_happens_after_the_holding_time_does_not_count():
    assert trade(150, 160, 170, 180, limit=100) == (0.3, builder.TIMED, 100)
    assert trade(50, 160, 170, 180, limit=100)[1] == builder.TP1 | builder.TIMED


def one_coin_path(prices: list[tuple[float, float, float]]) -> pbars.Minutes:
    """Minutes of one coin from (high, low, close) per minute; minute 0 is the entry at 100."""
    rows = np.array([(100.0, 100.0, 100.0)] + prices, dtype=np.float32)
    return pbars.Minutes(0, ["X"], rows[:, 0:1].copy(), rows[:, 1:2].copy(), rows[:, 2:3].copy())


def touch(minutes: pbars.Minutes, side: int):
    one = lambda dtype: np.zeros(1, dtype=dtype)          # noqa: E731
    return builder._touch_times(minutes.high, minutes.low, minutes.close, one(np.int64), one(np.int64),
                                np.array([100.0]), np.array([0.01]), side, np.array([[1.0, 2.0]] * 2),
                                np.array([[2.0]] * 2), np.array([3, 6], dtype=np.int64))


def test_the_path_is_read_minute_by_minute():
    path = one_coin_path([(100.5, 99.9, 100.4), (101.2, 100.3, 101.0), (101.1, 99.9, 100.2), (100.3, 99.0, 99.2),
                          (99.5, 97.9, 98.5), (99.0, 98.0, 98.8), (99.0, 98.0, 98.8)])
    t_fav, t_adv, t_back, held, valid = touch(path, 1)            # arrays are [case, holding time, level]
    assert valid[0] and list(t_fav[0, 1]) == [2, builder.INF]     # 101 touched in minute 2, 102 never
    assert list(t_fav[0, 0]) == [2, builder.INF]                  # the same for the three-minute hold
    assert t_back[0, 1, 0] == 3                                   # back at the entry the minute after
    assert t_adv[0, 1, 0] == 5                                    # 98 touched in minute 5 ...
    assert t_adv[0, 0, 0] == builder.INF                          # ... which a three-minute hold never sees
    assert held[0] == pytest.approx([0.2, -1.2], abs=1e-4)        # result of holding 3 and 6 minutes, in typical moves
    t_fav, t_adv, t_back, held, valid = touch(path, -1)           # the same path, sold
    assert list(t_fav[0, 1]) == [4, 5] and list(t_fav[0, 0]) == [builder.INF, builder.INF]
    assert t_adv[0, 1, 0] == builder.INF and held[0] == pytest.approx([-0.2, 1.2], abs=1e-4)
    assert not touch(one_coin_path([(100.5, 99.9, 100.4)] * 5), 1)[4][0]      # the path ends before the holding time


def test_a_coin_holds_one_trade_at_a_time():
    n = 3
    t_fav = np.full((n, 1, 3), builder.INF, dtype=np.int32)
    t_adv = np.full((n, 1, 1), 40, dtype=np.int32)
    t_back = np.full((n, 1, 3), builder.INF, dtype=np.int32)
    held, valid = np.zeros((n, 1)), np.ones(n, dtype=bool)
    unit, conf = np.full(n, 0.01), np.array([0.9, 0.9, 0.5])
    plan = np.array([0, 0, 1, 2, 0, 0.0, 0.0])
    args = (unit, conf, np.zeros(n, dtype=np.int64), np.array([100, 120, 150], dtype=np.int64), plan,
            np.array([60], dtype=np.int64), np.array([[1.0, 2.0, 4.0]]), np.array([[2.0]]), np.array(W), 0.001)
    taken, net, flags, minutes = builder._simulate(np.arange(n, dtype=np.int64), t_fav, t_adv, t_back, held, valid, *args)
    assert list(taken) == [True, False, True]             # the second case came while the first trade was open
    assert net[0] == pytest.approx(-2.0 * 0.01 - 0.001) and flags[0] == builder.STOPPED and minutes[0] == 40
    picky = plan.copy()
    picky[6] = 0.55                                       # the plan only takes cases the model backs
    assert list(builder._simulate(np.arange(n, dtype=np.int64), t_fav, t_adv, t_back, held, valid, *args[:4], picky,
                                  *args[5:])[0]) == [True, False, False]


def test_the_grid_is_checked_and_counted():
    grid = builder.clean_grid(SETTINGS["ladder"])
    plans = builder.plans_of(grid)
    assert plans.shape == (2 * 4 * 2 * 2 * 2, 7)          # stops x target triples x holds x breakeven x confidence
    assert (plans[:, 1] < plans[:, 2]).all() and (plans[:, 2] < plans[:, 3]).all()
    assert builder.levels(grid, "stops") == pytest.approx(np.array([[0.5, 1.0]]) * np.sqrt([[3.0], [6.0]]))
    root = 6 ** 0.5                                       # distances grow with the square root of the holding time
    described = builder.describe_plan(plans[-1], -1, grid, 0.004, 300)
    ladder = described["ladder"]
    assert described["side"] == "sell" and ladder["hold_bars"] == 6 and ladder["breakeven"] and ladder["min_confidence"] == 0.55
    assert ladder["stop_x"] == 1 and ladder["targets_x"] == [1, 2, 3]
    assert ladder["stop"] == pytest.approx(root) and ladder["targets"] == pytest.approx([root, 2 * root, 3 * root])
    assert described["typical"]["hold_move"] == pytest.approx(0.004 * root)
    assert described["typical"]["stop"] == pytest.approx(0.004 * root) and described["typical"]["hold_seconds"] == 1800
    prices = builder.ladder_prices(100.0, 0.004, -1, ladder)
    assert prices["stop"] == pytest.approx(100 + 0.4 * root)
    assert prices["targets"] == pytest.approx([100 - 0.4 * root, 100 - 0.8 * root, 100 - 1.2 * root])
    for bad in ({"targets": [1, 2]}, {"weights": [0.5, 0.5, 0.5]}, {"holds": [0]}, {"holds": [99]}, {"stops": [-1]},
                {"confidence": [1.5]}):
        with pytest.raises(ValueError):
            builder.clean_grid({**SETTINGS["ladder"], **bad})


def test_a_strategy_is_searched_tested_on_unseen_months_and_saved(trained):
    doc, base = trained["strategy"], trained["base"]
    assert doc["training_id"] == trained["training"]["id"] and doc["analysis_id"] == trained["study"]["id"]
    assert doc["name"] == "followers" and doc["settings"]["plans"] == 128 and doc["settings"]["cost_bps"] == 5
    items = {(item["timeframe"], item["pattern"]): item for item in doc["items"]}
    assert all(item["status"] == "ok" for item in items.values())
    buy, sell = items[("5m", "up_in_step")], items[("5m", "down_in_step")]
    assert buy["side"] == "buy" and sell["side"] == "sell"
    for item in (buy, sell):
        oos, ladder = item["oos"], item["ladder"]
        assert item["edge"] and oos["edge"] and oos["net"] > 0.001 and oos["n"] > 100 and oos["t_stat"] > 3
        assert oos["months_tested"] == 3 and oos["months_traded"] == 3    # the first test month only feeds the search
        assert oos["tp_rates"][0] >= oos["tp_rates"][1] >= oos["tp_rates"][2] > 0
        assert oos["tp_rates"][0] > 0.4 and oos["win_rate"] > 0.5 and oos["profit_factor"] > 1.5
        assert abs(oos["stop_rate"] + oos["even_rate"] + oos["time_rate"] + oos["tp_rates"][2] - 1.0) < 0.35
        assert oos["equity"][-1][1] == pytest.approx(oos["total"]) and oos["max_drawdown"] >= 0
        assert sum(m["n"] for m in oos["by_month"]) == oos["n"] and set(oos["by_coin"]) <= set(COINS)
        assert oos["by_coin"]["FOLA"]["net"] > oos["by_coin"]["NOISE"]["net"]
        assert ladder["stop_x"] in (0.5, 1) and ladder["targets"] == sorted(ladder["targets"]) and ladder["hold_bars"] in (3, 6)
        assert ladder["stop"] == pytest.approx(ladder["stop_x"] * ladder["hold_bars"] ** 0.5)
        assert item["typical"]["stop"] == pytest.approx(ladder["stop"] * item["typical"]["unit"])
        assert item["in_sample"]["n"] >= oos["n"] and item["profitable_in_sample"]
        assert np.array(item["surface"]["net"], dtype=float).shape == (2, 2) and "_trades" not in item
    assert doc["by_timeframe"]["5m"]["edge"] and doc["by_timeframe"]["5m"]["patterns"] == 2
    assert doc["summary"]["edges"] >= 2 and doc["summary"]["best"]["edge"]
    assert store.listing("strategy", base)[0]["id"] == doc["id"]
    assert store.children("training", trained["training"]["id"], base) == [doc["id"]]
    assert store.children("analysis", trained["study"]["id"], base) == [trained["training"]["id"]]


def test_a_strategy_needs_known_patterns_and_enough_cases(trained, minute_store):
    base, tid = trained["base"], trained["training"]["id"]
    for bad in ({"patterns": []}, {"patterns": [{"timeframe": "1h", "pattern": "up_in_step"}]},
                {"patterns": [{"timeframe": "5m", "pattern": "sideways"}]},
                {"patterns": [{"timeframe": "5m", "pattern": "up_in_step"}], "cost_bps": 999}):
        with pytest.raises(ValueError):
            builder.run(tid, bad, SETTINGS, base=base, data_store=minute_store)
    with pytest.raises(ValueError, match="training was not found"):
        builder.run("t-20240101-000000", {"patterns": [{"timeframe": "5m", "pattern": "up_in_step"}]}, SETTINGS,
                    base=base, data_store=minute_store)
    rare = builder.run(tid, {"patterns": [{"timeframe": "15m", "pattern": "up_opposite"}]},
                       {**SETTINGS, "ladder": {**SETTINGS["ladder"], "min_trades": 5000}}, base=base,
                       data_store=minute_store)
    assert rare["items"][0]["status"] == "too_few" and "5000 are needed" in rare["items"][0]["note"]
    assert rare["summary"]["built"] == 0 and rare["summary"]["best"] is None
    store.delete("strategy", rare["id"], base)


# --------------------------------------------------------------------------- live
def hand_bars(rows: list[tuple[float, float, float, float]], timeframe: str = "5m") -> pbars.Bars:
    """Bars of one coin from (open, high, low, close); five-minute bars unless told otherwise."""
    data = np.array(rows, dtype=np.float64)
    step = pbars.step_ms(timeframe)
    return pbars.Bars(timeframe, np.arange(len(rows), dtype=np.int64) * step, ["X"],
                      *(data[:, i:i + 1].copy() for i in range(4)), np.ones((len(rows), 1)))


def hand_events(timeframe: str, at: list[int]) -> pev.Events:
    """Cases of the one coin at the given impact bars, each "Bitcoin jumps, the coin keeps pace"."""
    n, bar = len(at), np.array(at, dtype=np.int64)
    patterns = np.zeros((n, len(pev.PATTERN_KEYS)), dtype=bool)
    patterns[:, pev.PATTERN_KEYS.index("up_in_step")] = True
    return pev.Events(
        timeframe=timeframe, symbols=["X"], leader="BTC", threshold=2.5, bar=bar, col=np.zeros(n, dtype=np.int64),
        time_ms=(bar + 1) * pbars.step_ms(timeframe), direction=np.ones(n, dtype=np.int8),
        unit=np.full(n, 0.01), coin_ret=np.zeros(n), lead_ret=np.full(n, 0.01),
        features=np.zeros((n, len(pev.FEATURES))), patterns=patterns)


LADDER = {"stop": 2.0, "targets": [1.0, 2.0, 4.0], "hold_bars": 4, "breakeven": False, "min_confidence": 0.0}


def test_a_live_trade_is_followed_bar_by_bar():
    bars = hand_bars([(100, 100, 100, 100), (100, 101.5, 99.5, 101.2), (101.2, 102.1, 101.0, 101.8),
                      (101.8, 101.9, 97.0, 97.5), (97.5, 98, 97, 97.2)])
    out = live.follow_trade(bars, 0, 1, 100.0, 0.01, 1, LADDER, list(W), 0.001)
    assert out["state"] == "stopped" and out["targets_hit"] == 2 and not out["stop_moved"]
    assert out["result"] == pytest.approx(0.5 * 0.01 + 0.25 * 0.02 - 0.25 * 0.02 - 0.001) and out["running"] is None
    even = live.follow_trade(bars, 0, 1, 100.0, 0.01, 1, {**LADDER, "breakeven": True}, list(W), 0.001)
    assert even["state"] == "even" and even["stop_moved"] and even["result"] == pytest.approx(0.5 * 0.01 + 0.25 * 0.02 - 0.001)
    sold = live.follow_trade(bars, 0, 1, 100.0, 0.01, -1, LADDER, list(W), 0.001)     # the same bars, sold: 102 is the stop
    assert sold["state"] == "stopped" and sold["targets_hit"] == 0 and sold["result"] == pytest.approx(-0.02 - 0.001)


def test_a_live_trade_stays_open_until_a_level_or_the_clock():
    quiet = [(100, 100.4, 99.8, 100.2)] * 3
    out = live.follow_trade(hand_bars([(100, 100, 100, 100)] + quiet), 0, 1, 100.0, 0.01, 1, LADDER, list(W), 0.001)
    assert out["state"] == "open" and out["result"] is None and out["bars_in"] == 3
    assert out["running"] == pytest.approx(0.002 - 0.001)
    timed = live.follow_trade(hand_bars([(100, 100, 100, 100)] + quiet + [(100.2, 100.6, 100.0, 100.5)] * 2), 0, 1,
                              100.0, 0.01, 1, LADDER, list(W), 0.001)
    assert timed["state"] == "timed" and timed["result"] == pytest.approx(0.005 - 0.001) and timed["bars_in"] == 4
    both = live.follow_trade(hand_bars([(100, 100, 100, 100), (100, 101.5, 97.5, 99)]), 0, 1, 100.0, 0.01, 1, LADDER,
                             list(W), 0.001)
    assert both["state"] == "stopped" and both["targets_hit"] == 0        # stop and target in one bar: the stop counts
    win = live.follow_trade(hand_bars([(100, 100, 100, 100), (100, 104.5, 99.5, 104)]), 0, 1, 100.0, 0.01, 1, LADDER,
                            list(W), 0.001)
    assert win["state"] == "target" and win["targets_hit"] == 3
    assert win["result"] == pytest.approx(0.5 * 0.01 + 0.25 * 0.02 + 0.25 * 0.04 - 0.001)


def test_live_enters_where_the_backtest_did_and_a_coin_holds_one_trade_at_a_time():
    quiet = (100.2, 100.4, 99.8, 100.2)
    rows = [(100, 100, 100, 100), (100, 100.5, 99.9, 100.3), (100.3, 100.9, 100.2, 100.8)] + [quiet] * 4     # bars 0 to 6
    item = {"pattern": "up_in_step", "side": "buy", "label": "keeps pace", "edge": False, "ladder": LADDER}

    def read(timeframe, at, delay, item=item):
        return live.signals_of(hand_bars(rows, timeframe), hand_events(timeframe, at), np.full(len(at), 0.9), [item],
                               calibration={"p": [0.0, 1.0], "rate": [0.0, 1.0]}, weights=list(W), cost=0.001, delay=delay)

    # five-minute bars: the minutes inside a bar are not fetched, so the open of the next bar stands in for the entry
    five = read("5m", [0], 60)[0]
    assert five["entry"] == 100 and five["state"] == "timed" and five["bars_in"] == 4
    assert five["result"] == pytest.approx(0.002 - 0.001) and "last_bar" not in five
    assert five["expires_ms"] == five["time_ms"] + (1 + 4 * 5) * MS_PER_MINUTE and five["entry_delay_seconds"] == 60
    # one-minute bars: a minute after the close is the close of the next bar, and the trade is followed from there
    one = read("1m", [0], 60)[0]
    assert one["entry"] == 100.3 and not one["fresh"] and one["state"] == "timed"
    assert one["result"] == pytest.approx(100.2 / 100.3 - 1 - 0.001)
    assert one["expires_ms"] == one["time_ms"] + (1 + 4) * MS_PER_MINUTE
    assert read("1m", [0], 0)[0]["entry"] == 100                       # with no delay: the open of the next bar
    waiting = read("1m", [6], 60)[0]                                    # the bar has just closed: the entry is a minute away
    assert waiting["fresh"] and waiting["state"] == "new" and waiting["entry"] == 100.2
    entered = read("1m", [5], 60)[0]                                    # entered at the close of the newest bar
    assert not entered["fresh"] and entered["state"] == "open" and entered["bars_in"] == 0
    assert entered["entry"] == 100.2 and entered["running"] == pytest.approx(-0.001)

    # the trade of bar 0 lasts until bar 4 closes: the case of bar 2 comes while it is open and is left out
    taken = read("5m", [0, 2, 4], 60)
    assert [s["age_bars"] for s in taken] == [2, 6] and all(s["passes"] for s in taken)
    # on one-minute bars with a minute's delay it is entered and ended a bar later: the case of bar 3 is too
    # early, the case of bar 4 is entered at the close of bar 5, just as the first trade ends
    assert [s["age_bars"] for s in read("1m", [0, 3, 4], 60)] == [2, 6]
    # cases the strategy passes on take no trade, so they block nothing
    picky = {**item, "ladder": {**LADDER, "min_confidence": 0.95}}
    passed = read("5m", [0, 2, 4], 60, picky)
    assert len(passed) == 3 and not any(s["passes"] for s in passed)


def test_the_strategy_is_read_live_when_bitcoin_jumps(trained):
    frames = make_frames(make_returns(last_jump=0.012))    # the same market, with a jump in the bar that just closed
    now_ms = START_MS + N * MS_PER_MINUTE + 5_000
    out = live.read(trained["strategy"], trained["training"], fake_fetch(frames, in_progress=True), now_ms,
                    base=trained["base"])
    assert out["errors"] == {} and set(out["timeframes"]) == set(TFS) and out["leader"] == "BTC"
    seen = out["timeframes"]["5m"]
    assert seen["impact"] == "up" and seen["score"] > 2.5 and seen["threshold"] == 2.5
    assert seen["bar_close_ms"] == START_MS + N * MS_PER_MINUTE and seen["next_close_ms"] == seen["bar_close_ms"] + 300_000
    assert seen["price"] == pytest.approx(frames["BTC"]["close"][-1]) and len(seen["recent"]) == live.MONITOR_BARS
    board = seen["last_impact"]                            # every coin at that impact, most likely to rise first
    assert board["impact"] == "up" and board["age_bars"] == 0 and board["leader_move"] > 0.005
    assert {coin["symbol"] for coin in board["coins"]} == set(COINS)
    chances = [coin["model_chance_up"] for coin in board["coins"]]
    assert chances == sorted(chances, reverse=True) and all(0 < coin["chance_up"] < 1 for coin in board["coins"])
    assert {coin["response"] for coin in board["coins"]} <= set(pev.BASE_PATTERNS)
    assert {coin["signal"] for coin in board["coins"]} <= {"buy", None} and any(coin["signal"] for coin in board["coins"])
    fresh = [s for s in out["signals"] if s["fresh"] and s["timeframe"] == "5m"]
    assert {s["symbol"] for s in fresh} & set(FOLLOWERS) and all(s["side"] == "buy" for s in fresh)
    for s in fresh:
        assert s["pattern"] == "up_in_step" and s["state"] == "new" and s["age_bars"] == 0 and s["edge"]
        assert s["entry"] == pytest.approx(frames[s["symbol"]]["close"][-1])
        assert s["stop"] < s["entry"] < s["targets"][0] < s["targets"][1] < s["targets"][2]
        assert s["stop"] == pytest.approx(s["entry"] * (1 + s["stop_pct"]))
        assert s["targets"][2] == pytest.approx(s["entry"] * (1 + s["target_pcts"][2]))
        assert 0 < s["probability"] < 1 and s["leader_move"] > 0.005 and s["expires_ms"] > s["time_ms"]
    follower = next(s for s in fresh if s["symbol"] in FOLLOWERS)
    assert follower["probability"] > 0.6 and follower["passes"]
    older = [s for s in out["signals"] if not s["fresh"]]
    assert older and all(s["state"] in ("open", "stopped", "even", "target", "timed") for s in older)
    closed = [s for s in older if s["result"] is not None and s["passes"]]
    assert out["recent"]["closed"] == len(closed) and out["recent"]["wins"] == sum(s["result"] > 0 for s in closed)
    assert out["recent"]["net"] > 0                        # the planted follow-through keeps paying
    times = [s["time_ms"] for s in out["signals"]]
    assert times == sorted(times, reverse=True)
    only = live.read(trained["strategy"], trained["training"], fake_fetch(frames), now_ms, timeframes=["15m"],
                     base=trained["base"])
    assert set(only["timeframes"]) == {"15m"} and all(s["timeframe"] == "15m" for s in only["signals"])


def test_live_reads_what_it_can_when_a_coin_or_the_leader_is_missing(trained):
    frames = make_frames(make_returns(last_jump=0.012))
    now_ms = START_MS + N * MS_PER_MINUTE + 5_000
    out = live.read(trained["strategy"], trained["training"], fake_fetch(frames, missing=("FOLB",)), now_ms,
                    base=trained["base"])
    assert out["errors"] == {} and "FOLB" not in {s["symbol"] for s in out["signals"]}
    assert "FOLA" in {s["symbol"] for s in out["signals"]}
    down = live.read(trained["strategy"], trained["training"], fake_fetch(frames, missing=("BTC",)), now_ms,
                     base=trained["base"])
    assert set(down["errors"]) == set(TFS) and down["signals"] == [] and "BTC" in down["errors"]["5m"]


# --------------------------------------------------------------------------- one-second bars
def test_every_step_runs_on_one_second_bars(tmp_path):
    """Twelve days of seconds: LATE repeats Bitcoin's move two seconds later, SYNC in the same second."""
    seconds = 12 * 86_400
    rng = np.random.default_rng(17)
    btc = rng.normal(0.0, 0.00002, seconds)
    jumps = rng.random(seconds) < 0.01
    btc[jumps] += rng.choice([-1.0, 1.0], int(jumps.sum())) * 0.003
    btc[-1] += 0.006                                            # a jump in the last second, for the live read-out
    returns = {"BTC": btc, "LATE": 0.9 * np.concatenate([np.zeros(2), btc[:-2]]) + rng.normal(0.0, 0.00002, seconds),
               "SYNC": 0.9 * btc + rng.normal(0.0, 0.00002, seconds)}
    ts = START_MS + np.arange(seconds, dtype=np.int64) * 1000
    frames = {}
    root = tmp_path / "binance_spot_1s"
    for i, (sym, r) in enumerate(returns.items()):
        close = 100.0 * (i + 1) * np.exp(np.cumsum(r))
        open_ = np.concatenate([[100.0 * (i + 1)], close[:-1]])
        frames[sym] = pl.DataFrame({"open_time": ts, "open": open_, "high": np.maximum(open_, close), "low": np.minimum(open_, close),
                                    "close": close, "volume": np.ones(seconds), "quote_volume": np.full(seconds, 1000.0),
                                    "trades": rng.poisson(3.0, seconds).astype(np.int64)})
        dl._write_month(root / f"{sym}USDT", f"{sym}USDT", "2024-01", [frames[sym]], "1s")
    end = "2024-01-12"
    assert [row["symbol"] for row in dl.stored_list(store=root, interval="1s")] == ["BTC", "LATE", "SYNC"]
    assert dl.coverage(["LATE"], START, end, store=root, interval="1s")["LATE"]["coverage"] == 1.0
    assert dl.archive_url("BTCUSDT", "monthly", "2024-03", "1s").endswith("/klines/BTCUSDT/1s/BTCUSDT-1s-2024-03.zip")

    market = pbars.load_market(list(returns), START, end, ["1s", "1m"], store=root)
    one, minute = market.bars["1s"], market.bars["1m"]
    assert market.base == "1s" and market.minutes.step_ms == 1000 and market.minutes.n == seconds == one.n_bars
    assert market.minutes.close is one.close and one.close.dtype == np.float32      # the seconds are the path: one copy
    assert minute.n_bars == seconds // 60 and minute.close[7, 1] == pytest.approx(frames["LATE"]["close"][7 * 60 + 59], rel=1e-6)
    assert market.minutes.steps("1m") == 60 and market.end_ms == START_MS + seconds * 1000
    with pytest.raises(ValueError, match="cannot be built"):
        pbars.load_market(list(returns), START, end, ["1s"], store=root, base="1m")

    found = pev.add_outcomes(pev.find(one, "BTC", 2.5), market.minutes, delay=1)
    i = 50
    assert found.n > 5000 and found.entry_idx[i] == found.bar[i] + 1 and found.after.shape == (found.n, 8)
    assert found.time_ms[i] == START_MS + (found.bar[i] + 1) * 1000
    assert found.fwd[i, 0] == pytest.approx(np.log(float(one.close[found.bar[i] + 2, found.col[i]]) / found.entry[i]), abs=1e-6)

    seen = delay.structure(market, "BTC", START, end, store=root)
    assert seen["unit"] == "second" and seen["late_window"] == 60 and seen["late"] == ["LATE"]
    late = seen["coins"]["LATE"]
    assert late["xcorr"][seen["lags"].index(2)] > 0.8 and abs(late["xcorr"][seen["lags"].index(0)]) < 0.05
    assert late["late_share"] > 0.9 and seen["coins"]["SYNC"]["late_share"] < 0.1
    assert late["trades_per_day"] == pytest.approx(3 * 86_400, rel=0.02)

    settings = {**SETTINGS, "timeframes": ["1s", "1m"], "delay_seconds": 1}
    asked = {"coins": ["LATE", "SYNC"], "start": START, "end": end}
    with pytest.raises(ValueError, match="1-second bars"):
        analysis.clean_settings({**asked, "end": "2024-06-30"}, settings)
    assert analysis.clean_settings(asked, settings)["delay_seconds"] == 1          # a second is a step of this path
    study = analysis.run(asked, settings, base=tmp_path, data_store=root)
    assert study["data"]["base"] == "1s" and study["settings"]["timeframes"] == ["1s", "1m"]
    fast = study["timeframes"]["1s"]["fast"]
    assert fast["seconds"] == [1, 2, 3, 5, 10, 30, 60, 300]
    moves = study["timeframes"]["1s"]["coins"]["LATE"]["fast"]["moves"]
    assert abs(moves[0]) < 0.0002 and moves[1] > 0.0008 and moves[2] == pytest.approx(moves[1], abs=0.0003)   # all of it in second two
    assert study["delay"]["late"] == ["LATE"] and study["delay"]["unit"] == "second"

    doc = training.run(study["id"], {}, settings, base=tmp_path, data_store=root)
    assert doc["settings"]["test_days"] == 7 and doc["data"]["test_months"] == 1 and doc["settings"]["delay_seconds"] == 1
    second = doc["timeframes"]["1s"]
    assert second["auc"] > 0.7 and second["scored"] > 1000
    best = second["patterns"][0]
    assert best["oos"]["edge"] and best["oos"]["net"] > 0.0003 and best["by_coin"]["LATE"]["net"] > 0.0003

    strategy = builder.run(doc["id"], {"patterns": [{"timeframe": "1s", "pattern": best["key"]}]}, settings,
                           base=tmp_path, data_store=root)
    item = strategy["items"][0]
    assert item["status"] == "ok" and strategy["settings"]["base"] == "1s" and strategy["settings"]["delay_seconds"] == 1
    assert item["typical"]["hold_seconds"] == item["ladder"]["hold_bars"] and item["in_sample"]["net"] > 0.0003
    assert 0 < item["in_sample"]["avg_minutes"] <= item["ladder"]["hold_bars"] / 60

    # seconds are not watched live: a poll of a thousand bars cannot carry them, and the read-out says so
    asked = []
    out = live.read(strategy, doc, lambda pair, interval, limit: asked.append(interval), START_MS + seconds * 1000 + 200,
                    base=tmp_path)
    assert out["unwatched"] == ["1s"] and out["timeframes"] == {} and out["signals"] == [] and asked == []


def test_ten_minute_bars_are_read_live_from_five_minute_klines():
    rows = [[k * 300_000, 100 + k, 101 + k, 99 + k, 100.5 + k, 2.0, 0, 10.0, 0, 0, 0, 0] for k in range(1, 8)]
    merged = live.merge_klines(rows, 2, 600_000)
    assert [row[0] for row in merged] == [600_000, 1_200_000, 1_800_000]      # the lone first half is left out
    assert merged[0][1] == 102 and merged[0][2] == 104 and merged[0][3] == 101 and merged[0][4] == 103.5 and merged[0][7] == 20.0
    assert len(live.merge_klines(rows[:-1], 2, 600_000)) == 3 and live.merge_klines(rows[:-1], 2, 600_000)[-1][4] == 106.5
    assert pbars.LIVE_SOURCE["10m"] == ("5m", 2) and set(pbars.LIVE_SOURCE) == set(pbars.TIMEFRAMES)


# --------------------------------------------------------------------------- downloads from the listing day
def test_a_listing_date_is_asked_once_and_a_symbol_can_start_there(monkeypatch, tmp_path):
    from datetime import date

    asked = []

    class Answer:
        def __init__(self, rows):
            self.rows = rows

        def json(self):
            return self.rows

    def fake_get(url, *, params=None, timeout=60, retries=3):
        asked.append(params["symbol"])
        if params["symbol"] == "GHOSTUSDT":
            return None
        return Answer([[date_to_ms("2023-05-05"), "1", "1", "1", "1"]])

    monkeypatch.setattr(dl, "_http_get", fake_get)
    monkeypatch.setattr(dl, "_listings", {})
    assert dl.listing_date("pepe") == date(2023, 5, 5) and dl.listing_date("PEPEUSDT") == date(2023, 5, 5)
    assert dl.listing_date("GHOST") is None and asked == ["PEPEUSDT", "GHOSTUSDT"]

    seen = {}
    monkeypatch.setattr(dl, "download_symbol", lambda sym, start, end, **kw: seen.setdefault(sym, (start, end)) and {
        "symbol": sym, "status": "ok"})
    dl.download(["BTC", "PEPE"], "2017-01-01", "2024-01-31", store=tmp_path, starts={"PEPE": date(2023, 5, 5)})
    assert seen == {"BTC": ("2017-01-01", "2024-01-31"), "PEPE": (date(2023, 5, 5), "2024-01-31")}


# --------------------------------------------------------------------------- the store
def test_saved_documents_are_listed_linked_and_deleted(tmp_path):
    first = store.new_id("analysis", tmp_path)
    assert store.valid_id("analysis", first) and not store.valid_id("training", first)
    store.save("analysis", {"id": first, "created_at": "2024-01-01T00:00:00", "summary": {"coins": ["ETH"]}}, tmp_path)
    second = store.new_id("analysis", tmp_path)
    store.save("analysis", {"id": second, "created_at": "2024-01-02T00:00:00", "summary": {"coins": ["SOL"]}}, tmp_path)
    child = store.new_id("training", tmp_path)
    store.save("training", {"id": child, "analysis_id": first, "created_at": "2024-01-03T00:00:00"}, tmp_path)
    assert [item["id"] for item in store.listing("analysis", tmp_path)] == [second, first]
    assert store.listing("analysis", tmp_path)[0]["coins"] == ["SOL"]
    assert store.children("analysis", first, tmp_path) == [child] and store.children("analysis", second, tmp_path) == []
    assert store.load("analysis", first, tmp_path)["summary"] == {"coins": ["ETH"]}
    for bad in ("../../etc", "a-1", "t-20240101-000000", "", "a-20240101-000000/.."):
        assert store.load("analysis", bad, tmp_path) is None and not store.delete("analysis", bad, tmp_path)
    assert store.delete("analysis", second, tmp_path) and not store.delete("analysis", second, tmp_path)
    assert [item["id"] for item in store.listing("analysis", tmp_path)] == [first]
    assert store.listing("strategy", tmp_path) == []


# --------------------------------------------------------------------------- API
@pytest.fixture()
def client(minute_store, tmp_path, monkeypatch):
    """The app with the pipeline pointed at the synthetic market instead of the network."""
    import shutil
    import time

    import yaml
    from fastapi.testclient import TestClient

    from crypto_compare.desk import feeds

    shutil.copytree(minute_store, tmp_path / "data" / "binance_spot_1m")
    monkeypatch.setenv("CC_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CC_REPORTS_DIR", str(tmp_path / "reports"))
    config = tmp_path / "pipeline.yaml"
    config.write_text(yaml.safe_dump({"pipeline": SETTINGS}), encoding="utf-8")
    monkeypatch.setenv("CC_CONFIG", str(config))
    import main
    from routes import pipeline_routes

    monkeypatch.setattr(pipeline_routes, "_bars", {})
    monkeypatch.setattr(feeds, "recent_klines", fake_fetch(make_frames(make_returns(last_jump=0.012))))

    def wait(job_id, timeout=240):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = test_client.get(f"/api/jobs/{job_id}").json()
            if job["status"] in ("completed", "failed"):
                return job
            time.sleep(0.2)
        raise AssertionError("job did not finish in time")

    with TestClient(main.app) as test_client:
        test_client.wait = wait
        yield test_client


def test_pipeline_api_from_study_to_live_signals(client):
    options = client.get("/api/pipeline/options").json()
    assert options["defaults"]["cost_bps"] == 5 and options["timeframes"] == ["1s", "1m", "5m", "10m", "15m"]
    assert {row["symbol"] for row in options["stored"]} == set(SYMBOLS) and options["stored"][0]["first"] == START
    assert set(options["patterns"]) == set(pev.PATTERN_KEYS) and options["ref_horizon"] == pev.REF_HORIZON
    cover = client.get("/api/pipeline/coverage", params={"coins": "BTC,FOLA", "start": START, "end": END}).json()
    assert cover["ready"] and cover["coverage"]["FOLA"]["coverage"] == 1.0
    assert client.get("/api/pipeline/coverage", params={"coins": "GHOST", "start": START, "end": END}).json()["missing"] == ["GHOST"]
    assert client.get("/api/pipeline/analyses").json() == {"analyses": []}
    from datetime import date

    monkeypatch_listing = {"BTC": date(2017, 8, 17), "FOLA": None}
    import crypto_compare.data_loader as loader

    original, loader.listing_date = loader.listing_date, lambda sym: monkeypatch_listing.get(sym)
    try:
        assert client.get("/api/pipeline/listings", params={"coins": "btc,FOLA"}).json() == {
            "listings": {"BTC": "2017-08-17", "FOLA": None}}
    finally:
        loader.listing_date = original

    missing = client.post("/api/pipeline/analyses", json={**PERIOD, "coins": ["FOLA", "GHOST"]})
    assert missing.status_code == 409 and "GHOST" in missing.json()["detail"]
    assert client.post("/api/pipeline/analyses", json={**PERIOD, "threshold": 0.2}).status_code == 400

    started = client.post("/api/pipeline/analyses", json=PERIOD)
    assert started.status_code == 202 and started.json()["kind"] == "study"
    job = client.wait(started.json()["id"])
    assert job["status"] == "completed", job
    analysis_id = job["result"]["id"]
    assert job["result"]["coins"] == COINS and job["result"]["clear_findings"] >= 1
    study = client.get(f"/api/pipeline/analyses/{analysis_id}").json()
    assert study["timeframes"]["5m"]["coins"]["FOLA"]["up"]["follow_rates"][3] > 0.8
    assert [a["id"] for a in client.get("/api/pipeline/analyses").json()["analyses"]] == [analysis_id]

    assert client.post("/api/pipeline/trainings", json={"analysis_id": "a-20240101-000000"}).status_code == 404
    job = client.wait(client.post("/api/pipeline/trainings", json={"analysis_id": analysis_id}).json()["id"])
    assert job["status"] == "completed", job
    training_id = job["result"]["id"]
    assert job["result"]["edges"] >= 2 and any("model skill" in line["message"] for line in job["logs"])
    trained_doc = client.get(f"/api/pipeline/trainings/{training_id}").json()
    assert trained_doc["analysis_id"] == analysis_id and trained_doc["ranking"][0]["edge"]

    chosen = [{"timeframe": r["timeframe"], "pattern": r["key"]} for r in trained_doc["ranking"][:2]]
    assert client.post("/api/pipeline/strategies", json={"training_id": training_id, "patterns": []}).status_code == 400
    assert client.post("/api/pipeline/strategies", json={"training_id": training_id, "patterns": [
        {"timeframe": "1h", "pattern": "up_in_step"}]}).status_code == 400
    job = client.wait(client.post("/api/pipeline/strategies", json={
        "training_id": training_id, "patterns": chosen, "name": "top two"}).json()["id"])
    assert job["status"] == "completed", job
    strategy_id = job["result"]["id"]
    assert job["result"]["edges"] >= 1 and job["result"]["built"] == 2
    listed = client.get("/api/pipeline/strategies").json()["strategies"]
    assert listed[0]["id"] == strategy_id and listed[0]["name"] == "top two" and listed[0]["training_id"] == training_id

    out = client.get("/api/pipeline/live", params={"strategy_id": strategy_id}).json()
    assert out["strategy"]["id"] == strategy_id and out["strategy"]["analysis_id"] == analysis_id
    assert out["errors"] == {} and out["signals"] and out["timeframes"]
    signal = out["signals"][0]
    assert {"symbol", "side", "probability", "entry", "stop", "targets", "state", "edge"} <= set(signal)
    assert len(signal["targets"]) == 3
    assert client.get("/api/pipeline/live", params={"strategy_id": strategy_id, "timeframes": "2h"}).status_code == 400
    assert client.get("/api/pipeline/live", params={"strategy_id": "s-20240101-000000"}).status_code == 404

    # a document that others were made from cannot be pulled out from under them
    refused = client.delete(f"/api/pipeline/analyses/{analysis_id}")
    assert refused.status_code == 409 and training_id in refused.json()["detail"]
    assert client.delete(f"/api/pipeline/trainings/{training_id}").status_code == 409
    assert client.delete(f"/api/pipeline/strategies/{strategy_id}").json()["success"]
    assert client.delete(f"/api/pipeline/trainings/{training_id}").json()["success"]
    assert client.delete(f"/api/pipeline/analyses/{analysis_id}").json()["success"]
    assert client.get(f"/api/pipeline/analyses/{analysis_id}").status_code == 404
    for path in ("analyses", "trainings", "strategies"):
        assert client.get(f"/api/pipeline/{path}/..%2F..%2Fsecrets").status_code == 404
        assert client.delete(f"/api/pipeline/{path}/not-an-id").status_code == 404

    # stored price history can be deleted coin by coin, and nothing outside the store
    stored = {row["symbol"]: row for row in client.get("/api/pipeline/options").json()["stored"]}
    assert stored["NOISE"]["size_mb"] > 0 and stored["NOISE"]["months"] == 2
    for bad in (["../binance_spot_1m"], ["BTC/.."], ["a b"]):
        assert client.post("/api/pipeline/stored/delete", json={"symbols": bad}).status_code == 400
    assert client.post("/api/pipeline/stored/delete", json={"symbols": []}).status_code == 422
    out = client.post("/api/pipeline/stored/delete", json={"symbols": ["noise", "SYNC", "GHOST"]}).json()
    assert [(item["symbol"], item["months"]) for item in out["removed"]] == [("NOISE", 2), ("SYNC", 2), ("GHOST", 0)]
    assert out["freed_mb"] > 0
    left = {row["symbol"] for row in client.get("/api/pipeline/options").json()["stored"]}
    assert left == set(SYMBOLS) - {"NOISE", "SYNC"}
