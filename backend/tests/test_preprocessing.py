"""Features, labels and helpers - above all: no look-ahead."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare import preprocessing as pp


def test_log_returns():
    close = np.array([100.0, 110.0, 99.0])
    r = pp.log_returns(close)
    assert np.isnan(r[0])
    assert r[1] == pytest.approx(np.log(1.1))
    assert r[2] == pytest.approx(np.log(99 / 110))


def test_lag_and_rolling_helpers_match_naive_versions():
    x = np.arange(1.0, 11.0)
    assert np.isnan(pp.lag(x, 2)[:2]).all() and pp.lag(x, 2)[2:].tolist() == x[:-2].tolist()
    rs = pp.rolling_sum(x, 3)
    assert np.isnan(rs[:2]).all() and rs[2:].tolist() == [x[i - 2: i + 1].sum() for i in range(2, 10)]
    sd = pp.rolling_std(x, 4)
    assert sd[3] == pytest.approx(np.std(x[:4])) and sd[9] == pytest.approx(np.std(x[6:10]))


def test_paper_features_are_the_previous_bar_returns():
    rng = np.random.default_rng(0)
    lead = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, 50)))
    alt = 10 * np.exp(np.cumsum(rng.normal(0, 0.001, 50)))
    X, names = pp.build_features(lead, alt)
    assert names == ["leader_ret_1", "alt_ret_1"]
    r_lead, r_alt = pp.log_returns(lead), pp.log_returns(alt)
    assert np.isnan(X[:2]).all()                      # r[0] is unknown, so rows 0 and 1 are incomplete
    assert X[10, 0] == pytest.approx(r_lead[9]) and X[10, 1] == pytest.approx(r_alt[9])


@pytest.mark.parametrize("feature_set", ["paper", "extended", "alt_only", "leader_only"])
def test_features_never_use_the_current_or_future_bars(feature_set):
    """Row t must be identical no matter what happens at bars >= t."""
    rng = np.random.default_rng(1)
    n, cut = 200, 120
    lead = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    alt = 10 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    trades = rng.poisson(20, n).astype(float)
    base, _ = pp.build_features(lead, alt, trades, feature_set)

    lead2, alt2, trades2 = lead.copy(), alt.copy(), trades.copy()
    lead2[cut:] *= 1.5
    alt2[cut:] *= 0.5
    trades2[cut:] += 1000
    changed, _ = pp.build_features(lead2, alt2, trades2, feature_set)

    np.testing.assert_array_equal(base[: cut + 1], changed[: cut + 1])
    assert not np.array_equal(base[cut + 1:], changed[cut + 1:], equal_nan=True)


def test_extended_feature_definitions():
    rng = np.random.default_rng(2)
    lead = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, 60)))
    alt = 10 * np.exp(np.cumsum(rng.normal(0, 0.001, 60)))
    trades = rng.poisson(20, 60).astype(float)
    X, names = pp.build_features(lead, alt, trades, "extended")
    col = {n: X[:, i] for i, n in enumerate(names)}
    r_lead, r_alt = pp.log_returns(lead), pp.log_returns(alt)
    t = 40
    assert col["leader_ret_3"][t] == pytest.approx(r_lead[t - 3])
    assert col["leader_ret_sum5"][t] == pytest.approx(r_lead[t - 5: t].sum())
    assert col["catch_up_gap5"][t] == pytest.approx(r_lead[t - 5: t].sum() - r_alt[t - 5: t].sum())
    assert col["alt_vol_15"][t] == pytest.approx(np.std(r_alt[t - 15: t]))
    assert col["alt_log_trades_1"][t] == pytest.approx(np.log1p(trades[t - 1]))
    assert pp.LOOKBACK["extended"] >= 16


def test_unknown_feature_set_is_rejected():
    with pytest.raises(ValueError):
        pp.build_features(np.ones(5), np.ones(5), feature_set="nope")


def test_labels_follow_equation_five():
    r = np.array([np.nan, 0.0003, 0.0, -0.0002, 0.0001])
    assert pp.make_labels(r, 0.0001).tolist() == [-1, 1, 0, 0, 0]       # strictly greater than
    assert pp.make_labels(r, -0.0001).tolist() == [-1, 1, 1, 0, 1]


def test_valid_rows_needs_features_and_label():
    X = np.array([[np.nan, 1.0], [1.0, 1.0], [1.0, 1.0]])
    r = np.array([0.1, np.nan, 0.1])
    assert pp.valid_rows(X, r).tolist() == [False, False, True]


def test_atr_known_values():
    high = np.array([10.0, 11.0, 12.0, 11.5])
    low = np.array([9.0, 10.0, 10.5, 11.0])
    close = np.array([9.5, 10.5, 11.0, 11.2])
    # true ranges: 1.0, max(1, |11-9.5|, |10-9.5|)=1.5, max(1.5, 1.5, 0)=1.5, max(.5, .5, 0)=0.5
    out = pp.atr(high, low, close, window=2)
    assert np.isnan(out[0])
    assert out[1:].tolist() == pytest.approx([1.25, 1.5, 1.0])


def test_roll_estimator_recovers_a_planted_spread():
    """Trades bouncing between bid and ask around a random-walk mid price."""
    rng = np.random.default_rng(3)
    n, half_spread = 200_000, 0.0005
    mid = 100 * np.exp(np.cumsum(rng.normal(0, 0.0002, n)))
    side = rng.choice([-1.0, 1.0], n)
    price = mid * (1 + side * half_spread)
    estimate = pp.roll_half_spread(pp.log_returns(price))
    assert estimate == pytest.approx(half_spread, rel=0.05)
    assert pp.autocorr1(pp.log_returns(price)) < -0.3
    assert pp.roll_half_spread(pp.log_returns(mid)) < 0.00005   # no bounce -> (almost) no spread
