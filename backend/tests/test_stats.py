"""Lead-lag statistics, cross-checked against statsmodels where it implements the same thing."""
from __future__ import annotations

import contextlib
import io
import json
import warnings

import numpy as np
import pytest

from crypto_compare import stats_analysis as sa
from crypto_compare.preprocessing import log_returns
from crypto_compare.utils import to_jsonable


def planted(n: int = 20_000, seed: int = 0):
    rng = np.random.default_rng(seed)
    lead = rng.normal(0, 1, n)
    follower = 0.5 * np.concatenate([[0.0], lead[:-1]]) + rng.normal(0, 1, n)   # reacts one bar later
    sync = 0.5 * lead + rng.normal(0, 1, n)                                      # reacts in the same bar
    return lead, follower, sync


def test_cross_correlation_sign_convention():
    """Negative lag = the leader moved first."""
    lead, follower, sync = planted()
    xc_follower = sa.cross_correlation(follower, lead, 5)
    xc_sync = sa.cross_correlation(sync, lead, 5)
    assert max(xc_follower, key=xc_follower.get) == -1
    assert max(xc_sync, key=xc_sync.get) == 0
    assert xc_follower[-1] == pytest.approx(0.5 / np.sqrt(1.25), abs=0.02)
    assert abs(xc_follower[1]) < 0.03 and abs(xc_follower[0]) < 0.03
    assert sorted(xc_follower) == list(range(-5, 6))


def test_isi_is_high_for_immediate_and_low_for_delayed_reactions():
    lead, follower, sync = planted()
    isi_follower = sa.immediate_sensitivity(sa.cross_correlation(follower, lead))
    isi_sync = sa.immediate_sensitivity(sa.cross_correlation(sync, lead))
    assert isi_sync > 0.35
    assert isi_follower < 0.0 < isi_sync


def test_cross_correlation_handles_nan_and_constant_series():
    lead, follower, _ = planted(500)
    follower = follower.copy()
    follower[0] = np.nan
    assert np.isfinite(list(sa.cross_correlation(follower, lead).values())).all()
    assert set(sa.cross_correlation(np.zeros(100), lead[:100]).values()) == {0.0}


def test_granger_finds_the_planted_direction_only():
    lead, follower, _ = planted()
    forward = sa.granger_test(follower, lead, 1)
    backward = sa.granger_test(lead, follower, 1)
    assert forward["f"] > 1000 and forward["p"] < 1e-50
    assert backward["p"] > 0.01
    assert forward["df_num"] == 1 and forward["df_den"] == len(lead) - 1 - 3


@pytest.mark.parametrize("lags", [1, 3])
def test_granger_matches_statsmodels(lags):
    grangercausalitytests = pytest.importorskip("statsmodels.tsa.stattools").grangercausalitytests
    lead, follower, _ = planted(3000, seed=4)
    ours = sa.granger_test(follower, lead, lags)
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        ref = grangercausalitytests(np.column_stack([follower, lead]), maxlag=[lags])
    f_ref, p_ref, df_den, df_num = ref[lags][0]["ssr_ftest"]
    assert ours["f"] == pytest.approx(f_ref, rel=1e-8)
    assert ours["p"] == pytest.approx(p_ref, rel=1e-6, abs=1e-300)
    assert (ours["df_num"], ours["df_den"]) == (int(df_num), int(df_den))


def test_granger_with_too_little_data_returns_nan():
    out = sa.granger_test(np.array([1.0, 2.0]), np.array([2.0, 1.0]), 1)
    assert np.isnan(out["f"])


def test_var_and_impulse_responses_match_statsmodels():
    VAR = pytest.importorskip("statsmodels.tsa.api").VAR
    rng = np.random.default_rng(5)
    n = 4000
    data = np.zeros((n, 3))
    shocks = rng.normal(0, 1, (n, 3))
    for t in range(1, n):
        data[t, 0] = 0.1 * data[t - 1, 0] + shocks[t, 0]
        data[t, 1] = 0.4 * data[t - 1, 0] - 0.2 * data[t - 1, 1] + shocks[t, 1] + 0.3 * shocks[t, 0]
        data[t, 2] = 0.2 * data[t - 1, 1] + shocks[t, 2]
    ours = sa.fit_var(data, 3)
    ref = VAR(data).fit(3, trend="c")
    np.testing.assert_allclose(ours["coefs"], ref.coefs, atol=1e-8)
    np.testing.assert_allclose(ours["sigma_u"], ref.sigma_u, atol=1e-8)
    np.testing.assert_allclose(sa.orth_irf(ours["coefs"], ours["sigma_u"], 10), ref.irf(10).orth_irfs, atol=1e-8)
    assert ours["coefs"][0][1, 0] == pytest.approx(0.4, abs=0.05)     # variable 0 at t-1 drives variable 1


def test_irf_bootstrap_bands_contain_the_estimate_and_are_reproducible():
    lead, follower, _ = planted(3000, seed=6)
    var = sa.fit_var(np.column_stack([lead, follower]), 2)
    irf = sa.orth_irf(var["coefs"], var["sigma_u"], 5)[:, :, 0]
    lower, upper = sa.irf_bootstrap(var, 5, n_boot=40, seed=1)
    assert lower.shape == irf.shape == (6, 2)
    assert (lower <= irf + 1e-9).mean() > 0.9 and (irf <= upper + 1e-9).mean() > 0.9
    assert irf[1, 1] > 0.3 and lower[1, 1] > 0.3          # the follower responds one period later
    again = sa.irf_bootstrap(var, 5, n_boot=40, seed=1)
    np.testing.assert_array_equal(lower, again[0])


def test_liquidity_test():
    trades = [1e3, 1e4, 1e5, 1e6, 1e7, 1e8]
    out = sa.liquidity_test([0.0, 0.1, 0.25, 0.3, 0.5, 0.6], trades)
    assert out["r"] > 0.95 and out["p"] < 0.01 and out["df"] == 4 and out["ci_low"] > 0.5
    reverse = sa.liquidity_test([0.6, 0.5, 0.3, 0.25, 0.1, 0.0], trades)
    assert reverse["p"] > 0.95
    assert sa.liquidity_test([0.1, 0.2], [10, 20])["r"] is None


def test_full_analysis_on_the_synthetic_panel(panel):
    out = sa.analyze(panel, "BTC", ["LAGA", "LAGB", "SYNC"], n_boot=10)
    assert out["symbols"] == ["LAGA", "LAGB", "SYNC"] and out["lags"] == list(range(-5, 6))
    assert out["peak_lag"] == {"LAGA": -1, "LAGB": -1, "SYNC": 0}
    assert out["isi"]["SYNC"] > 0.5 > out["isi"]["LAGA"]
    kinds = {f["symbol"]: f["kind"] for f in out["findings"]}
    assert kinds == {"LAGA": "lagged", "LAGB": "lagged", "SYNC": "immediate"}
    assert out["granger"]["LAGA"]["leader_to_alt"]["p"] < 1e-10
    assert out["granger"]["LAGA"]["alt_to_leader"]["p"] > 0.001
    assert out["zero_trade_pct"]["LAGB"] > 5
    assert out["var"]["order"] == ["BTC", "LAGA", "LAGB", "SYNC"]
    # BTC shock: SYNC reacts at once, LAGA only a period later
    assert out["irf"]["response"]["SYNC"][0] > 5 * abs(out["irf"]["response"]["LAGA"][0])
    assert out["irf"]["response"]["LAGA"][1] > 5 * abs(out["irf"]["response"]["SYNC"][1])
    json.dumps(to_jsonable(out))                         # must be serialisable for the API

    quick = sa.analyze(panel, "BTC", ["LAGA"], with_var=False)
    assert "var" not in quick and "irf" not in quick


def test_returns_helper_consistency(panel):
    r = log_returns(panel.get("close", "BTC"))
    assert np.isnan(r[0]) and np.isfinite(r[1:]).all()
