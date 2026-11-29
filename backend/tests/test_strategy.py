"""Strategy simulators: the paper's equations, execution models and barrier exits."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare import strategy as st
from crypto_compare._jit import HAVE_NUMBA

FEE = 0.001


def paper_arrays(r, fee=FEE):
    """Execution arrays for the paper's assumption: fill at the signal bar's close, fee only."""
    r = np.asarray(r, dtype=float)
    n = len(r)
    return st.ExecArrays(r, r, np.zeros(n), np.full(n, fee), np.ones(n, dtype=bool), False, False)


def paper_formula(entry, hold, r, fee):
    """Direct transcription of Eq. (6), (7) and (10)."""
    delta_prev, total, deltas, phis = 0, 0.0, [], []
    for t in range(len(r)):
        enter = entry[t] == 1 and delta_prev == 0
        delta = 1 if enter or (hold[t] == 1 and delta_prev == 1) else 0
        phi = 1 if enter or (hold[t] == 0 and delta_prev == 1) else 0
        total += delta * r[t] - phi * fee
        deltas.append(delta)
        phis.append(phi)
        delta_prev = delta
    return np.exp(total) - 1, deltas, phis


def make_market(o, h, l, c, prev0=100.0, quote_volume=None, trades=None):
    o, h, l, c = (np.asarray(a, dtype=float) for a in (o, h, l, c))
    n = len(c)
    return st.Market(
        symbol="X", open=o, high=h, low=l, close=c, prev_close=np.concatenate([[prev0], c[:-1]]),
        quote_volume=np.full(n, 1e6) if quote_volume is None else np.asarray(quote_volume, dtype=float),
        trades=np.full(n, 10.0) if trades is None else np.asarray(trades, dtype=float),
    )


# ----------------------------------------------------------------------------- lag strategy
def test_lag_strategy_hand_worked_example():
    r = [0.01, 0.02, -0.01, 0.03, 0.01, -0.02]
    entry = [0, 1, 0, 0, 1, 0]
    hold = [0, 0, 1, 0, 0, 1]
    sim = st.simulate_lag(entry, hold, paper_arrays(r))
    #        flat   enter        hold    exit   enter        hold
    assert sim.lr.tolist() == pytest.approx([0.0, 0.02 - FEE, -0.01, -FEE, 0.01 - FEE, -0.02])
    assert sim.exposure.tolist() == [0, 1, 1, 0, 1, 1]
    assert sim.entries.tolist() == [False, True, False, False, True, False]
    assert sim.exits.tolist() == [False, False, False, True, False, False]
    assert sim.turnover.sum() == 3 and sim.n_trades == 2
    assert sim.total_return == pytest.approx(np.exp(0.02 - 0.01 + 0.01 - 0.02 - 3 * FEE) - 1)


def test_alt_rising_three_bars_gives_one_round_trip():
    """Entry on the first rise, held while the hold model says so, sold when it stops."""
    r = [0.0, 0.01, 0.01, 0.01, -0.005, 0.0]
    entry = [0, 1, 1, 1, 0, 0]
    hold = [0, 1, 1, 1, 0, 0]
    sim = st.simulate_lag(entry, hold, paper_arrays(r))
    assert sim.exposure.tolist() == [0, 1, 1, 1, 0, 0]
    assert np.flatnonzero(sim.entries).tolist() == [1] and np.flatnonzero(sim.exits).tolist() == [4]
    assert sim.total_return == pytest.approx(np.exp(0.03 - 2 * FEE) - 1)


def test_no_re_entry_in_the_bar_that_sells():
    """Eq. (6): a position closed at t stays closed for bar t even if f_entry = 1."""
    r = [0.01, 0.01, 0.01, 0.01]
    sim = st.simulate_lag([1, 1, 1, 1], [1, 0, 0, 0], paper_arrays(r))
    assert sim.exposure.tolist() == [1, 0, 1, 0]
    assert sim.turnover.tolist() == [1, 1, 1, 1]


def test_lag_kernel_equals_the_paper_formula_on_random_signals():
    rng = np.random.default_rng(0)
    for _ in range(25):
        n = 400
        r = rng.normal(0, 0.002, n)
        entry, hold = rng.integers(0, 2, n), rng.integers(0, 2, n)
        expected, deltas, phis = paper_formula(entry, hold, r, FEE)
        sim = st.simulate_lag(entry, hold, paper_arrays(r))
        assert sim.total_return == pytest.approx(expected, rel=1e-10)
        assert sim.exposure.tolist() == deltas and sim.turnover.tolist() == phis


@pytest.mark.skipif(not HAVE_NUMBA, reason="numba not installed")
def test_compiled_and_pure_python_kernels_agree():
    rng = np.random.default_rng(1)
    n = 300
    args = (rng.integers(0, 2, n).astype(np.int8), rng.integers(0, 2, n).astype(np.int8), rng.normal(0, 0.002, n),
            rng.normal(0, 0.002, n), rng.normal(0, 0.0005, n), np.full(n, FEE), rng.random(n) > 0.1, True)
    for fast, slow in zip(st._lag_kernel(*args), st._lag_kernel.py_func(*args)):
        np.testing.assert_allclose(fast, slow)

    o = 100 + rng.normal(0, 0.5, n).cumsum()
    c = o + rng.normal(0, 0.3, n)
    h, l = np.maximum(o, c) + 0.2, np.minimum(o, c) - 0.2
    prev = np.concatenate([[o[0]], c[:-1]])
    bargs = (args[0], o, h, l, c, prev, np.ones(n), np.full(n, FEE), np.ones(n, dtype=bool), False,
             0.004, 0.003, 0.002, 0.5, 20, True)
    for fast, slow in zip(st._barrier_kernel(*bargs), st._barrier_kernel.py_func(*bargs)):
        np.testing.assert_allclose(fast, slow)


def test_invalid_signals_never_open_a_position_and_always_close_one():
    sim = st.simulate_lag([-1, 1, 0, 0], [0, 0, -1, 0], paper_arrays([0.01] * 4))
    assert sim.exposure.tolist() == [0, 1, 0, 0]


def test_close_at_end_charges_the_final_exit():
    arrays = paper_arrays([0.01, 0.01])
    arrays.close_at_end = True
    sim = st.simulate_lag([1, 0], [0, 1], arrays)
    assert sim.total_return == pytest.approx(np.exp(0.02 - 2 * FEE) - 1)
    assert sim.exits.tolist() == [False, True]


def test_buy_and_hold_pays_one_fee_each_way():
    r = np.array([np.nan, 0.01, -0.02, 0.03])
    bh = st.buy_and_hold(r, FEE)
    assert bh.total_return == pytest.approx(np.exp(0.02 - 2 * FEE) - 1)        # Eq. (9)
    assert bh.n_trades == 1 and bh.exposure.mean() == 1.0


# ----------------------------------------------------------------------------- execution models
def test_paper_execution_arrays():
    m = make_market(o=[100, 101, 103], h=[102, 104, 104], l=[99, 100, 101], c=[101, 103, 102])
    arr = st.build_exec_arrays(m, st.ExecutionModel(fee_rate=FEE))
    assert arr.r_hold.tolist() == pytest.approx(np.log([101 / 100, 103 / 101, 102 / 103]).tolist())
    assert arr.r_entry is arr.r_hold and not arr.r_exit.any()
    assert arr.cost.tolist() == [FEE] * 3 and arr.can_trade.all() and not arr.next_open


def test_next_open_fill_earns_open_to_open():
    """Buy at open[1], sell at open[2]: the trade earns exactly ln(open[2] / open[1])."""
    m = make_market(o=[100, 101.5, 103.5, 102], h=[102, 104, 104, 103], l=[99, 100, 101, 101], c=[101, 103, 102, 102.5])
    execution = st.ExecutionModel(name="no", fill="next_open", fee_rate=0.0)
    arr = st.build_exec_arrays(m, execution)
    assert arr.r_entry[1] == pytest.approx(np.log(103 / 101.5))
    assert arr.r_exit[2] == pytest.approx(np.log(103.5 / 103))
    sim = st.simulate_lag([0, 1, 0, 0], [0, 0, 0, 0], arr)
    assert sim.lr.sum() == pytest.approx(np.log(103.5 / 101.5))


def test_spread_and_fee_are_both_charged():
    m = make_market(o=[100, 100], h=[100, 100], l=[100, 100], c=[100, 100])
    arr = st.build_exec_arrays(m, st.ExecutionModel(name="s", fee_rate=0.0002, half_spread=0.0005))
    sim = st.simulate_lag([1, 0], [0, 0], arr)
    assert sim.total_return == pytest.approx(np.exp(-2 * 0.0007) - 1)


def test_require_trades_blocks_fills_in_silent_bars():
    m = make_market(o=[100] * 4, h=[100] * 4, l=[100] * 4, c=[100, 101, 102, 103], trades=[5, 0, 5, 5])
    arr = st.build_exec_arrays(m, st.ExecutionModel(name="rt", fill="next_open", require_trades=True, fee_rate=0.0))
    assert arr.can_trade.tolist() == [True, False, True, True]
    sim = st.simulate_lag([0, 1, 1, 0], [0, 0, 1, 0], arr)
    assert np.flatnonzero(sim.entries).tolist() == [2]            # bar 1 had no trade to fill against

    # with a fill at the signal bar's close it is that bar (t-1) that must have traded
    arr_close = st.build_exec_arrays(m, st.ExecutionModel(name="rc", fill="close", require_trades=True, fee_rate=0.0))
    assert arr_close.can_trade.tolist() == [False, True, False, True]


def test_participation_cap_and_impact():
    m = make_market(o=[100] * 3, h=[100] * 3, l=[100] * 3, c=[100] * 3, quote_volume=[1e6, 5_000, 20_000])
    execution = st.ExecutionModel(name="big", fill="next_open", fee_rate=0.0, notional_usdt=1000,
                                  max_participation=0.1, impact_coeff=0.1)
    arr = st.build_exec_arrays(m, execution)
    assert arr.can_trade.tolist() == [True, False, True]          # 1000 / 5000 = 20% > 10%
    assert arr.cost[0] == pytest.approx(0.1 * 1000 / 1e6)
    assert arr.cost[2] == pytest.approx(0.1 * 0.05)


def test_position_is_held_when_the_exit_cannot_fill():
    m = make_market(o=[100] * 4, h=[100] * 4, l=[100] * 4, c=[100, 101, 102, 103], trades=[5, 5, 0, 5])
    arr = st.build_exec_arrays(m, st.ExecutionModel(name="h", fill="next_open", require_trades=True, fee_rate=0.0))
    sim = st.simulate_lag([1, 0, 0, 0], [0, 1, 0, 0], arr)
    assert sim.exposure.tolist() == [1, 1, 1, 0] and np.flatnonzero(sim.exits).tolist() == [3]


def test_delay_signal():
    sig = np.array([1, 0, 1, 1, 0], dtype=np.int8)
    assert st.delay_signal(sig, 0) is sig
    assert st.delay_signal(sig, 2).tolist() == [0, 0, 1, 0, 1]


def test_exec_arrays_subset_and_cache():
    m = make_market(o=[100, 101, 102], h=[101, 102, 103], l=[99, 100, 101], c=[101, 102, 103])
    execution = st.ExecutionModel(fee_rate=FEE)
    arr = st.build_exec_arrays(m, execution)
    assert st.build_exec_arrays(m, execution) is arr
    part = arr.subset(np.array([False, True, True]))
    assert len(part.r_hold) == 2 and part.r_hold[0] == arr.r_hold[1]


def test_execution_model_from_config():
    e = st.ExecutionModel.from_dict({"name": "x", "fill": "next_open", "half_spread": "roll", "delay_bars": 1},
                                    fee_rate=0.0002, roll_half_spread=0.0004)
    assert (e.fill, e.half_spread, e.fee_rate, e.delay_bars) == ("next_open", 0.0004, 0.0002, 1)
    assert st.ExecutionModel.from_dict({"name": "y", "half_spread": 0.001}, 0.0002).half_spread == 0.001
    with pytest.raises(ValueError):
        st.ExecutionModel.from_dict({"name": "bad", "fill": "vwap"}, 0.0002)
    with pytest.raises(ValueError):
        st.ExecutionModel.from_dict({"name": "bad", "half_spread": "guess"}, 0.0002)
    with pytest.raises(ValueError):
        st.ExecutionModel.from_dict({"name": "bad", "slipage": 1}, 0.0002)


# ----------------------------------------------------------------------------- barrier exits
def barrier(entry, market, rule, fee=0.0, next_open=False):
    n = len(market.close)
    execution = st.ExecutionModel(name="t", fill="next_open" if next_open else "close", fee_rate=fee)
    arrays = st.build_exec_arrays(market, execution)
    return st.simulate_barrier(entry, market, arrays, rule, np.ones(n, dtype=bool))


def test_time_exit_holds_exactly_n_bars():
    m = make_market(o=[100, 100.5, 101.5], h=[101, 102, 102], l=[99.5, 100, 101], c=[100.5, 101.5, 101])
    sim = barrier([1, 0, 0], m, st.ExitRule(name="t2", type="barrier", timeout=2), fee=FEE)
    assert sim.exposure.tolist() == [1, 1, 0]
    assert np.flatnonzero(sim.exits).tolist() == [1]
    assert sim.lr.sum() == pytest.approx(np.log(101.5 / 100) - 2 * FEE)


def test_take_profit_fills_at_the_target():
    m = make_market(o=[100, 100.5], h=[100.8, 102], l=[99.5, 100], c=[100.5, 101.5])
    sim = barrier([1, 0], m, st.ExitRule(name="tp", type="barrier", tp=0.01, timeout=10))
    assert sim.lr.sum() == pytest.approx(np.log(101 / 100))
    assert sim.exits.tolist() == [False, True]


def test_stop_is_assumed_first_when_both_barriers_are_touched():
    m = make_market(o=[100], h=[101.5], l=[98.5], c=[100])
    sim = barrier([1], m, st.ExitRule(name="b", type="barrier", tp=0.01, sl=0.01))
    assert sim.lr.sum() == pytest.approx(np.log(0.99))
    assert sim.entries.tolist() == [True] and sim.exits.tolist() == [True]


def test_gap_through_the_stop_fills_at_the_open():
    m = make_market(o=[100, 98], h=[100.5, 98.5], l=[99.5, 97], c=[100, 97.5])
    sim = barrier([1, 0], m, st.ExitRule(name="sl", type="barrier", sl=0.01))
    assert sim.lr.sum() == pytest.approx(np.log(98 / 100))


def test_partial_take_profit_then_final_target():
    m = make_market(o=[100, 101], h=[101.2, 102.5], l=[99.9, 100.8], c=[101, 102.2])
    rule = st.ExitRule(name="p", type="barrier", tp1=0.01, tp1_fraction=0.5, tp=0.02, sl=0.05)
    sim = barrier([1, 0], m, rule, fee=FEE)
    # bar 0: half sold at 101, the other half marked at the close 101 -> +1% on the account
    assert sim.lr[0] == pytest.approx(np.log(1.01) - FEE * 1.5)
    assert sim.exposure.tolist() == [1.0, 0.5]
    # bar 1: remaining half sold at 102
    assert sim.lr[1] == pytest.approx(np.log(1 + 0.5 * (102 / 101 - 1)) - FEE * 0.5)
    assert sim.turnover.sum() == pytest.approx(2.0)


def test_trailing_stop_ratchets_up():
    m = make_market(o=[100, 101.5], h=[102.2, 101.6], l=[99.5, 100.5], c=[102, 100.6])
    sim = barrier([1, 0], m, st.ExitRule(name="tr", type="barrier", sl=0.01, trailing=True))
    assert sim.lr.sum() == pytest.approx(np.log(100.98 / 100))        # stop moved from 99 to 102 * 0.99


def test_barrier_with_next_open_fill_enters_at_the_open():
    m = make_market(o=[100.4, 101], h=[100.6, 101.2], l=[100.2, 100.9], c=[100.5, 101.1])
    sim = barrier([1, 0], m, st.ExitRule(name="t1", type="barrier", timeout=1), next_open=True)
    assert sim.lr.sum() == pytest.approx(np.log(100.5 / 100.4))


def test_a_new_trade_can_start_only_after_the_exit_bar():
    m = make_market(o=[100] * 4, h=[100.1] * 4, l=[99.9] * 4, c=[100] * 4)
    sim = barrier([1, 1, 1, 1], m, st.ExitRule(name="t1", type="barrier", timeout=1), fee=FEE)
    assert sim.entries.tolist() == [True] * 4 and sim.exits.tolist() == [True] * 4
    sim2 = barrier([1, 1, 1, 1], m, st.ExitRule(name="t2", type="barrier", timeout=2), fee=FEE)
    assert sim2.entries.tolist() == [True, False, True, False]


def test_atr_barriers_use_only_past_bars():
    rng = np.random.default_rng(2)
    n = 60
    c = 100 + rng.normal(0, 0.3, n).cumsum()
    o = np.concatenate([[100], c[:-1]])
    m = make_market(o, np.maximum(o, c) + 0.2, np.minimum(o, c) - 0.2, c)
    unit = m.atr_unit(14)
    assert np.isnan(unit[:14]).all() and np.isfinite(unit[14:]).all()
    m2 = make_market(o, np.maximum(o, c) + 0.2, np.minimum(o, c) - 0.2, c)
    m2.high[40:] += 5                                               # change the future
    np.testing.assert_array_equal(unit[:41], m2.atr_unit(14)[:41])
    assert (unit[14:] >= st.MIN_BARRIER_UNIT).all()

    entry = np.zeros(n, dtype=np.int8)
    entry[5] = 1                                                    # ATR not available yet -> no trade
    entry[30] = 1
    sim = barrier(entry, m, st.ExitRule(name="atr", type="barrier", atr=True, tp=2.0, sl=1.0, timeout=10))
    assert np.flatnonzero(sim.entries).tolist() == [30]


def test_exit_rule_validation():
    assert st.ExitRule.from_dict({"name": "m", "type": "model"}).type == "model"
    with pytest.raises(ValueError):
        st.ExitRule.from_dict({"name": "x", "type": "barrier"})
    with pytest.raises(ValueError):
        st.ExitRule.from_dict({"name": "x", "type": "barrier", "timeout": 5, "trailing": True})
    with pytest.raises(ValueError):
        st.ExitRule.from_dict({"name": "x", "type": "magic"})
    with pytest.raises(ValueError):
        st.ExitRule.from_dict({"name": "x", "type": "barrier", "timeout": 5, "stoploss": 1})
