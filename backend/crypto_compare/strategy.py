"""Strategy simulation: the paper's lag strategy, execution models and exit variants.

Timeline of one bar ``t`` (see ``preprocessing`` for the indexing convention):

* the signal for bar ``t`` is computed from data up to the close of bar ``t-1``;
* ``fill = "close"``     -> the order fills at ``close[t-1]`` (the paper's assumption);
* ``fill = "next_open"`` -> the order fills at ``open[t]``, the first trade of the next minute.

Every simulator returns per-bar *log* returns of the account, so cumulative return is
``exp(sum) - 1`` exactly as in Eq. (9) and (10). Costs are subtracted in log space, which
for a 0.02% fee is the paper's formula.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from ._jit import njit
from .data_loader import Panel
from .preprocessing import atr as average_true_range

MIN_BARRIER_UNIT = 0.0005  # floor for ATR-based barriers: 5 bps of price


# --------------------------------------------------------------------------- inputs
@dataclass
class ExecutionModel:
    """How orders are filled and what they cost."""

    name: str = "paper_close"
    fill: str = "close"            # "close" | "next_open"
    fee_rate: float = 0.0002       # per trade
    half_spread: float = 0.0       # extra cost per trade, fraction of price
    delay_bars: int = 0            # act this many bars after the signal
    require_trades: bool = False   # only fill in bars that printed at least one trade
    notional_usdt: float = 0.0     # order size; 0 disables the liquidity checks below
    max_participation: float = 0.1 # largest share of the bar's quote volume an order may take
    impact_coeff: float = 0.0      # linear impact: cost += impact_coeff * participation
    close_at_end: bool = False     # charge an exit if a position is still open at the end

    @classmethod
    def from_dict(cls, spec: dict[str, Any], fee_rate: float, roll_half_spread: float = 0.0) -> "ExecutionModel":
        """Build from a config entry; ``half_spread: roll`` takes the supplied Roll estimate."""
        spec = dict(spec)
        half_spread = spec.pop("half_spread", 0.0)
        if isinstance(half_spread, str):
            if half_spread != "roll":
                raise ValueError("half_spread must be a number or 'roll'")
            half_spread = roll_half_spread
        fill = spec.get("fill", "close")
        if fill not in ("close", "next_open"):
            raise ValueError("fill must be 'close' or 'next_open'")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(spec) - known
        if unknown:
            raise ValueError(f"unknown execution settings: {sorted(unknown)}")
        return cls(fee_rate=float(spec.pop("fee_rate", fee_rate)), half_spread=float(half_spread), **spec)


@dataclass
class ExitRule:
    """How a position is closed.

    ``type = "model"`` uses the hold classifier. ``type = "barrier"`` closes on the first of:
    stop-loss, take-profit, time-out. ``tp`` / ``sl`` / ``tp1`` are fractions of the entry
    price, or multiples of the ATR when ``atr`` is true.
    """

    name: str = "model_hold"
    type: str = "model"
    tp: float | None = None
    sl: float | None = None
    tp1: float | None = None
    tp1_fraction: float = 0.5
    timeout: int = 0
    atr: bool = False
    atr_window: int = 14
    trailing: bool = False

    @classmethod
    def from_dict(cls, spec: dict[str, Any]) -> "ExitRule":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(spec) - known
        if unknown:
            raise ValueError(f"unknown exit settings: {sorted(unknown)}")
        rule = cls(**spec)
        if rule.type not in ("model", "barrier"):
            raise ValueError("exit type must be 'model' or 'barrier'")
        if rule.type == "barrier" and not (rule.tp or rule.sl or rule.timeout):
            raise ValueError(f"exit '{rule.name}' needs at least one of tp, sl or timeout")
        if rule.trailing and not rule.sl:
            raise ValueError(f"exit '{rule.name}': a trailing stop needs sl")
        return rule


@dataclass
class Market:
    """Price and liquidity arrays of one coin over the full panel."""

    symbol: str
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    prev_close: np.ndarray
    quote_volume: np.ndarray
    trades: np.ndarray
    _cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_panel(cls, panel: Panel, symbol: str) -> "Market":
        close = panel.get("close", symbol).astype(np.float64)
        prev_close = np.full(close.shape, np.nan)
        prev_close[1:] = close[:-1]
        return cls(
            symbol=symbol,
            open=panel.get("open", symbol).astype(np.float64),
            high=panel.get("high", symbol).astype(np.float64),
            low=panel.get("low", symbol).astype(np.float64),
            close=close,
            prev_close=prev_close,
            quote_volume=np.nan_to_num(panel.get("quote_volume", symbol).astype(np.float64)),
            trades=np.nan_to_num(panel.get("trades", symbol).astype(np.float64)),
        )

    def atr_unit(self, window: int) -> np.ndarray:
        """ATR / close known at the decision time (lagged one bar), floored at 5 bps."""
        key = ("atr", window)
        if key not in self._cache:
            with np.errstate(divide="ignore", invalid="ignore"):
                unit = average_true_range(self.high, self.low, self.close, window) / self.close
            lagged = np.full(unit.shape, np.nan)
            lagged[1:] = unit[:-1]
            self._cache[key] = np.where(np.isfinite(lagged), np.maximum(lagged, MIN_BARRIER_UNIT), np.nan)
        return self._cache[key]


@dataclass
class ExecArrays:
    """Per-bar quantities the simulators need, already shaped by an execution model."""

    r_hold: np.ndarray     # log return of a bar held from the previous close to this close
    r_entry: np.ndarray    # log return earned in the bar in which the position is opened
    r_exit: np.ndarray     # log return earned in the bar in which the position is closed
    cost: np.ndarray       # cost per unit of turnover (fee + half spread + impact)
    can_trade: np.ndarray  # whether an order can fill in this bar
    next_open: bool
    close_at_end: bool

    def subset(self, mask: np.ndarray) -> "ExecArrays":
        return ExecArrays(self.r_hold[mask], self.r_entry[mask], self.r_exit[mask], self.cost[mask],
                          self.can_trade[mask], self.next_open, self.close_at_end)


def _safe_log_ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.log(num / den)
    out[~np.isfinite(out)] = 0.0
    return out


def build_exec_arrays(market: Market, execution: ExecutionModel) -> ExecArrays:
    """Translate an execution model into per-bar return / cost / tradability arrays."""
    key = ("exec", execution.name, execution.fill, execution.fee_rate, execution.half_spread,
           execution.require_trades, execution.notional_usdt, execution.max_participation,
           execution.impact_coeff, execution.close_at_end)
    if key in market._cache:
        return market._cache[key]

    n = len(market.close)
    r_hold = _safe_log_ratio(market.close, market.prev_close)
    next_open = execution.fill == "next_open"
    if next_open:
        r_entry = _safe_log_ratio(market.close, market.open)
        r_exit = _safe_log_ratio(market.open, market.prev_close)
        fill_volume, fill_trades = market.quote_volume, market.trades
    else:
        r_entry = r_hold
        r_exit = np.zeros(n)
        fill_volume = np.concatenate([[0.0], market.quote_volume[:-1]])  # liquidity of the signal bar
        fill_trades = np.concatenate([[0.0], market.trades[:-1]])

    cost = np.full(n, execution.fee_rate + execution.half_spread, dtype=np.float64)
    can_trade = np.isfinite(market.prev_close) & np.isfinite(market.close) & (market.prev_close > 0)
    if execution.require_trades:
        can_trade &= fill_trades > 0
    if execution.notional_usdt > 0:
        with np.errstate(divide="ignore", invalid="ignore"):
            participation = np.where(fill_volume > 0, execution.notional_usdt / fill_volume, np.inf)
        can_trade &= participation <= execution.max_participation
        cost = cost + execution.impact_coeff * np.minimum(participation, execution.max_participation)

    arrays = ExecArrays(r_hold, r_entry, r_exit, cost, can_trade, next_open, execution.close_at_end)
    market._cache[key] = arrays
    return arrays


def delay_signal(signal: np.ndarray, bars: int) -> np.ndarray:
    """Act ``bars`` later: ``out[t] = signal[t - bars]`` (no signal for the first bars)."""
    if bars <= 0:
        return signal
    out = np.zeros_like(signal)
    out[bars:] = signal[: len(signal) - bars]
    return out


@dataclass
class SimResult:
    """Per-bar outcome of a simulation."""

    lr: np.ndarray        # log return of the account
    exposure: np.ndarray  # fraction of the account in the market during the bar
    turnover: np.ndarray  # fraction of the account traded in the bar
    entries: np.ndarray   # bar opened a trade
    exits: np.ndarray     # bar fully closed a trade

    @property
    def total_return(self) -> float:
        return float(np.expm1(self.lr.sum()))

    @property
    def n_trades(self) -> int:
        return int(self.entries.sum())


# --------------------------------------------------------------------------- kernels
@njit
def _lag_kernel(entry_sig, hold_sig, r_hold, r_entry, r_exit, cost, can_trade, close_at_end):
    """Eq. (6), (7) and (10): enter when flat and f_entry = 1, stay while f_hold = 1."""
    n = entry_sig.shape[0]
    lr = np.zeros(n)
    expo = np.zeros(n)
    turn = np.zeros(n)
    ent = np.zeros(n, dtype=np.bool_)
    ext = np.zeros(n, dtype=np.bool_)
    holding = False
    for t in range(n):
        if not holding:
            if entry_sig[t] == 1 and can_trade[t]:
                holding = True
                lr[t] = r_entry[t] - cost[t]
                expo[t] = 1.0
                turn[t] = 1.0
                ent[t] = True
        else:
            if hold_sig[t] != 1 and can_trade[t]:
                holding = False
                lr[t] = r_exit[t] - cost[t]
                turn[t] = 1.0
                ext[t] = True
            else:
                lr[t] = r_hold[t]
                expo[t] = 1.0
    if close_at_end and holding and n > 0:
        lr[n - 1] -= cost[n - 1]
        turn[n - 1] += 1.0
        ext[n - 1] = True
    return lr, expo, turn, ent, ext


@njit
def _barrier_kernel(entry_sig, op, hi, lo, cl, prev_cl, unit, cost, can_trade, next_open,
                    tp_mult, sl_mult, tp1_mult, tp1_frac, timeout, trailing):
    """Entry from the entry model; exit on stop-loss, take-profit(s) or time-out.

    Within a bar the stop is checked before the targets (the conservative ordering when
    both are touched). A bar that opens beyond a barrier fills at the open, not at the barrier.
    """
    n = entry_sig.shape[0]
    lr = np.zeros(n)
    expo = np.zeros(n)
    turn = np.zeros(n)
    ent = np.zeros(n, dtype=np.bool_)
    ext = np.zeros(n, dtype=np.bool_)
    frac = 0.0
    tp_price = np.inf
    tp1_price = np.inf
    sl_price = -np.inf
    sl_dist = 0.0
    tp1_done = True
    bars = 0
    for t in range(n):
        ref = prev_cl[t]
        turnover = 0.0
        if frac == 0.0:
            if entry_sig[t] != 1 or not can_trade[t]:
                continue
            entry_price = op[t] if next_open else prev_cl[t]
            u = unit[t]
            if not (entry_price > 0.0) or not (u > 0.0):
                continue
            frac = 1.0
            turnover = 1.0
            ent[t] = True
            ref = entry_price
            bars = 0
            if tp_mult < np.inf:
                tp_price = entry_price * (1.0 + tp_mult * u)
            else:
                tp_price = np.inf
            if sl_mult < np.inf:
                sl_dist = sl_mult * u
                sl_price = entry_price * (1.0 - sl_dist)
            else:
                sl_dist = 0.0
                sl_price = -np.inf
            if tp1_mult < np.inf and tp1_frac > 0.0:
                tp1_price = entry_price * (1.0 + tp1_mult * u)
                tp1_done = False
            else:
                tp1_price = np.inf
                tp1_done = True

        expo[t] = frac
        ret = 0.0
        if lo[t] <= sl_price:
            px = sl_price
            if op[t] < sl_price:
                px = op[t]
            ret += frac * (px / ref - 1.0)
            turnover += frac
            frac = 0.0
        else:
            if (not tp1_done) and hi[t] >= tp1_price:
                px = tp1_price
                if op[t] > tp1_price:
                    px = op[t]
                part = frac * tp1_frac
                ret += part * (px / ref - 1.0)
                turnover += part
                frac -= part
                tp1_done = True
            if hi[t] >= tp_price:
                px = tp_price
                if op[t] > tp_price:
                    px = op[t]
                ret += frac * (px / ref - 1.0)
                turnover += frac
                frac = 0.0
            else:
                ret += frac * (cl[t] / ref - 1.0)
                bars += 1
                if timeout > 0 and bars >= timeout:
                    turnover += frac
                    frac = 0.0
                elif trailing and sl_dist > 0.0:
                    trail = cl[t] * (1.0 - sl_dist)
                    if trail > sl_price:
                        sl_price = trail
        if frac == 0.0:
            ext[t] = True
        lr[t] = np.log(1.0 + ret) - cost[t] * turnover
        turn[t] = turnover
    return lr, expo, turn, ent, ext


# --------------------------------------------------------------------------- public API
def simulate_lag(entry_signal: np.ndarray, hold_signal: np.ndarray, arrays: ExecArrays) -> SimResult:
    """The paper's two-model strategy on a contiguous slice of bars."""
    out = _lag_kernel(
        np.ascontiguousarray(entry_signal, dtype=np.int8),
        np.ascontiguousarray(hold_signal, dtype=np.int8),
        np.ascontiguousarray(arrays.r_hold), np.ascontiguousarray(arrays.r_entry),
        np.ascontiguousarray(arrays.r_exit), np.ascontiguousarray(arrays.cost),
        np.ascontiguousarray(arrays.can_trade), bool(arrays.close_at_end),
    )
    return SimResult(*out)


def simulate_barrier(entry_signal: np.ndarray, market: Market, arrays: ExecArrays, rule: ExitRule,
                     mask: np.ndarray) -> SimResult:
    """Entry model plus a barrier / time-based exit on the bars selected by ``mask``.

    ``arrays`` must already be restricted to ``mask``; ``market`` is the full-length series.
    """
    unit = market.atr_unit(rule.atr_window)[mask] if rule.atr else np.ones(int(np.count_nonzero(mask)))
    inf = np.inf
    out = _barrier_kernel(
        np.ascontiguousarray(entry_signal, dtype=np.int8),
        np.ascontiguousarray(market.open[mask]), np.ascontiguousarray(market.high[mask]),
        np.ascontiguousarray(market.low[mask]), np.ascontiguousarray(market.close[mask]),
        np.ascontiguousarray(market.prev_close[mask]), np.ascontiguousarray(unit),
        np.ascontiguousarray(arrays.cost), np.ascontiguousarray(arrays.can_trade), bool(arrays.next_open),
        float(rule.tp) if rule.tp else inf,
        float(rule.sl) if rule.sl else inf,
        float(rule.tp1) if rule.tp1 else inf,
        float(rule.tp1_fraction),
        int(rule.timeout or 0),
        bool(rule.trailing),
    )
    return SimResult(*out)


def buy_and_hold(r_hold: np.ndarray, fee_rate: float) -> SimResult:
    """Benchmark of Eq. (8) and (9): buy at the start, sell at the end, one fee each."""
    lr = np.nan_to_num(np.asarray(r_hold, dtype=np.float64)).copy()
    n = len(lr)
    turnover = np.zeros(n)
    entries = np.zeros(n, dtype=bool)
    exits = np.zeros(n, dtype=bool)
    if n:
        lr[0] -= fee_rate
        lr[-1] -= fee_rate
        turnover[0] += 1.0
        turnover[-1] += 1.0
        entries[0] = True
        exits[-1] = True
    return SimResult(lr, np.ones(n), turnover, entries, exits)


def with_fee(execution: ExecutionModel, **changes: Any) -> ExecutionModel:
    """Copy of an execution model with some fields replaced."""
    return replace(execution, **changes)
