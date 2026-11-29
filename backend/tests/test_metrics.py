"""Performance metrics, Deflated Sharpe Ratio and Probability of Backtest Overfitting."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare import metrics as mt
from crypto_compare.strategy import SimResult


def sim_from(lr, expo, ent, ext):
    lr = np.asarray(lr, dtype=float)
    return SimResult(lr, np.asarray(expo, dtype=float), np.asarray(ent, dtype=float) + np.asarray(ext, dtype=float),
                     np.asarray(ent, dtype=bool), np.asarray(ext, dtype=bool))


def test_max_drawdown():
    lr = np.log([1.10, 0.5, 1.2])        # equity 1.0 -> 1.1 -> 0.55 -> 0.66
    assert mt.max_drawdown(lr) == pytest.approx(0.5)
    assert mt.max_drawdown(np.log([0.9])) == pytest.approx(0.1)     # a loss from the start counts
    assert mt.max_drawdown(np.array([])) == 0.0
    assert mt.max_drawdown(np.log([1.1, 1.2])) == 0.0


def test_sharpe_ratio():
    r = np.array([0.01, -0.01, 0.02, 0.0])
    assert mt.sharpe_ratio(r) == pytest.approx(r.mean() / r.std(ddof=1))
    assert mt.sharpe_ratio(r, 4) == pytest.approx(2 * r.mean() / r.std(ddof=1))
    assert mt.sharpe_ratio(np.zeros(10)) == 0.0 and mt.sharpe_ratio(np.array([0.1])) == 0.0


def test_trade_statistics():
    #         enter  hold   exit         enter+exit in one bar
    sim = sim_from(lr=[0.0, 0.019, -0.01, -0.001, 0.0, 0.004],
                   expo=[0, 1, 1, 0, 0, 1],
                   ent=[0, 1, 0, 0, 0, 1],
                   ext=[0, 0, 0, 1, 0, 1])
    pnl, duration = mt.trade_stats(sim)
    assert pnl.tolist() == pytest.approx([0.008, 0.004])
    assert duration.tolist() == [2, 1]
    out = mt.summarize(sim)
    assert out["n_trades"] == 2 and out["hit_rate"] == 1.0
    assert out["avg_duration_bars"] == 1.5
    assert out["total_return"] == pytest.approx(np.exp(0.012) - 1)
    assert out["exposure"] == pytest.approx(0.5) and out["bars"] == 6


def test_summarize_without_trades():
    out = mt.summarize(sim_from([0.0] * 4, [0] * 4, [0] * 4, [0] * 4))
    assert out["n_trades"] == 0 and out["hit_rate"] is None and out["total_return"] == 0.0 and out["sharpe"] == 0.0


def test_open_trade_at_the_end_is_counted():
    sim = sim_from(lr=[0.01, 0.02], expo=[1, 1], ent=[1, 0], ext=[0, 0])
    pnl, duration = mt.trade_stats(sim)
    assert pnl.tolist() == pytest.approx([0.03]) and duration.tolist() == [2]


def test_portfolio_starts_equal_weight_and_is_never_rebalanced():
    a = sim_from(np.log([1.1, 1.0]), [1, 1], [1, 0], [0, 1])     # +10%, then flat
    b = sim_from(np.log([0.9, 1.2]), [1, 1], [1, 0], [0, 1])     # -10%, then +20%
    port = mt.portfolio_returns([a, b])
    # value: 1.00 -> (1.10 + 0.90) / 2 = 1.00 -> (1.10 + 1.08) / 2 = 1.09
    assert port.tolist() == pytest.approx([0.0, 0.09])
    # so its total return is the mean of the coins' total returns, the quantity of Eq. (11)
    assert np.prod(1 + port) - 1 == pytest.approx(np.mean([a.total_return, b.total_return]))
    assert len(mt.portfolio_returns([])) == 0


# ----------------------------------------------------------------------------- Deflated Sharpe Ratio
def test_probabilistic_sharpe_ratio():
    assert mt.probabilistic_sharpe_ratio(0.0, 0.0, 1000, 0.0, 3.0) == pytest.approx(0.5)
    assert mt.probabilistic_sharpe_ratio(0.1, 0.0, 1000, 0.0, 3.0) > 0.99
    assert mt.probabilistic_sharpe_ratio(0.1, 0.0, 30, 0.0, 3.0) < 0.75          # same Sharpe, fewer bars
    assert mt.probabilistic_sharpe_ratio(0.1, 0.0, 1000, 0.0, 3.0) > mt.probabilistic_sharpe_ratio(0.1, 0.05, 1000, 0.0, 3.0)
    assert np.isnan(mt.probabilistic_sharpe_ratio(0.1, 0.0, 2, 0.0, 3.0))


def test_expected_maximum_sharpe_grows_with_the_number_of_trials():
    assert mt.expected_max_sharpe(0.1, 1) == 0.0
    values = [mt.expected_max_sharpe(0.1, n) for n in (2, 10, 100, 1000)]
    assert values == sorted(values) and values[0] > 0
    # reference value for the best of 10 standard-normal draws (~1.57)
    assert mt.expected_max_sharpe(1.0, 10) == pytest.approx(1.57, abs=0.03)


def test_dsr_rejects_the_best_of_many_random_strategies():
    """Pick the luckiest of 100 strategies with no skill: the DSR must not be convinced."""
    rng = np.random.default_rng(0)
    verdicts = []
    for _ in range(30):
        trials = rng.normal(0, 0.01, (2000, 100))
        sharpes = np.array([mt.sharpe_ratio(trials[:, k]) for k in range(100)])
        best = int(np.argmax(sharpes))
        out = mt.deflated_sharpe_ratio(trials[:, best], sharpes)
        assert out["psr_zero"] > out["dsr"]                         # deflation always lowers confidence
        verdicts.append(out["dsr"])
    assert np.mean(np.array(verdicts) < 0.8) > 0.8
    assert np.mean(verdicts) < 0.65


def test_dsr_accepts_a_genuinely_good_strategy():
    rng = np.random.default_rng(1)
    trials = rng.normal(0, 0.01, (5000, 16))
    trials[:, 3] += 0.002                                          # real edge: per-bar Sharpe 0.2
    sharpes = np.array([mt.sharpe_ratio(trials[:, k]) for k in range(16)])
    out = mt.deflated_sharpe_ratio(trials[:, 3], sharpes)
    assert out["dsr"] > 0.99 and out["n_trials"] == 16 and out["n_obs"] == 5000
    assert out["threshold"] > 0 and out["sharpe_annual"] == pytest.approx(out["sharpe"] * np.sqrt(mt.MINUTES_PER_YEAR))


def test_dsr_hurdle_is_capped_at_the_zero_skill_dispersion():
    """Configurations that lose systematically must not inflate the 'luck' hurdle."""
    rng = np.random.default_rng(2)
    n = 5000
    chosen = rng.normal(0.001, 0.01, n)                            # per-bar Sharpe 0.1
    trial_sharpes = np.array([0.1, -3.0, -2.5, -2.8, 0.09, 0.08])  # some fee-churning disasters
    out = mt.deflated_sharpe_ratio(chosen, trial_sharpes)
    assert out["trial_sharpe_std"] > 1.0
    assert out["null_sharpe_std"] == pytest.approx(1 / np.sqrt(n - 1))
    assert out["threshold"] == pytest.approx(mt.expected_max_sharpe(out["null_sharpe_std"], 6))
    assert out["dsr"] > 0.99


def test_dsr_with_degenerate_input():
    out = mt.deflated_sharpe_ratio(np.zeros(100), np.zeros(5))
    assert out["dsr"] is None and out["sharpe"] == 0.0


# ----------------------------------------------------------------------------- PBO
def test_pbo_is_about_half_for_pure_noise():
    rng = np.random.default_rng(3)
    values = [mt.pbo_cscv(rng.normal(0, 0.01, (2000, 20)), 10)["pbo"] for _ in range(12)]
    assert 0.3 < np.mean(values) < 0.7


def test_pbo_is_low_when_one_configuration_is_truly_better():
    rng = np.random.default_rng(4)
    matrix = rng.normal(0, 0.01, (4000, 16))
    matrix[:, 5] += 0.003
    out = mt.pbo_cscv(matrix, 10)
    assert out["pbo"] < 0.05 and out["n_splits"] == 252 and out["n_configs"] == 16
    assert out["prob_oos_loss"] < 0.05 and out["median_logit"] > 1.0


def test_pbo_is_high_when_the_in_sample_winner_reverses():
    """Each configuration is good in one half of the data and bad in the other."""
    rng = np.random.default_rng(5)
    n = 4000
    matrix = rng.normal(0, 0.01, (n, 8))
    blocks = np.repeat(np.arange(8), n // 8)
    for k in range(8):
        matrix[blocks == k, k] += 0.01           # shines in its own block ...
        matrix[blocks != k, k] -= 0.002          # ... and bleeds everywhere else
    assert mt.pbo_cscv(matrix, 8)["pbo"] > 0.6


def test_pbo_needs_enough_data():
    assert mt.pbo_cscv(np.zeros((100, 1)), 10)["pbo"] is None
    assert mt.pbo_cscv(np.zeros((5, 4)), 10)["pbo"] is None
    out = mt.pbo_cscv(np.random.default_rng(6).normal(0, 1, (300, 4)), 7)
    assert out["n_blocks"] == 6 and out["n_splits"] == 20           # odd block counts are rounded down
