"""Bitcoin impacts: what every coin was doing when one happened, and what followed.

An *impact* is a bar in which the leader moved at least ``threshold`` times its typical bar
move. Every coin at every impact is one *event*. An event carries

* inputs known when the bar closed (how far the coin followed, the trend before, volume, ...),
  all measured in Bitcoin's direction so that jumps and drops teach the same model;
* the named patterns it belongs to;
* what happened next, measured from an entry ``delay`` minutes after the bar closed.

Timing: everything in the inputs is known at the close of the impact bar. The entry price is
the close of the minute ``delay`` minutes later, so a result never assumes a fill at a price
that was already gone when the signal could be seen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..utils import MS_PER_DAY, MS_PER_MINUTE
from .bars import TIMEFRAMES, Bars, Minutes

VOL_WINDOW = 288      # bars behind every "typical": a day of 5-minute bars, twelve days of hourly bars
MIN_WINDOW = 96
SHORT_WINDOW = 48
LOOKBACKS = (3, 12, 48, 288)
RELATIVE_LOOKBACKS = (12, 48, 288)
RECENT_BARS = 12
WARMUP = 2 * VOL_WINDOW        # bars before the first event: every input then has its full look-back
HORIZONS = (1, 3, 6, 12, 24)   # bars after an event at which the move is read
REF_HORIZON = 12               # the horizon the percentages are about: an hour on 5-minute bars, half a day on hourly bars
MAX_HOLD = 24                  # bars a trade may stay open: the longest path an event needs
MIN_UNIT = 0.0005              # a typical move is never taken to be smaller than 5 bps of price

BASE_PATTERNS = ("lagging", "in_step", "ahead", "opposite")
CONTEXT_PATTERNS = ("breakout", "climax", "snap_back", "trend_push")
PATTERN_NAMES = BASE_PATTERNS + CONTEXT_PATTERNS
PATTERN_KEYS = [f"{side}_{name}" for side in ("up", "down") for name in PATTERN_NAMES]

FEATURES = (
    ["impact_size", "direction", "coin_move", "lead", "beta", "corr"]
    + [f"btc_trend_{k}" for k in LOOKBACKS] + [f"coin_trend_{k}" for k in LOOKBACKS]
    + [f"rel_{k}" for k in RELATIVE_LOOKBACKS]
    + ["btc_volume", "coin_volume", "btc_vol_regime", "coin_vol_regime",
       "btc_range_48", "btc_range_288", "coin_range_48", "coin_range_288",
       "btc_close_loc", "coin_close_loc", "impacts_same", "impacts_opposite", "breadth", "coin_rank",
       "hour_sin", "hour_cos", "weekend", "liquidity"]
)


@dataclass
class Events:
    """Every coin at every Bitcoin impact of one timeframe, one row each."""

    timeframe: str
    symbols: list[str]
    leader: str
    threshold: float
    bar: np.ndarray           # index of the impact bar
    col: np.ndarray           # column of the coin
    time_ms: np.ndarray       # when the impact bar closed: the moment the event is known
    direction: np.ndarray     # +1 the leader jumped, -1 it dropped
    unit: np.ndarray          # the coin's typical bar move at that moment, as a fraction of price
    coin_ret: np.ndarray      # the coin's move in the impact bar (log return)
    lead_ret: np.ndarray      # the leader's move in the impact bar (log return)
    features: np.ndarray      # [events, inputs], columns as FEATURES
    patterns: np.ndarray      # bool [events, patterns], columns as PATTERN_KEYS
    impact_bars: int = 0      # bars with an impact (an impact gives one event per coin)
    usable_bars: int = 0      # bars after the warm-up
    # filled by ``add_outcomes``
    entry_idx: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.int64))
    entry: np.ndarray = field(default_factory=lambda: np.empty(0))
    fwd: np.ndarray = field(default_factory=lambda: np.empty((0, len(HORIZONS))))  # log return from the entry
    follow: np.ndarray = field(default_factory=lambda: np.empty(0))   # 1: the coin had moved Bitcoin's way REF_HORIZON bars on

    @property
    def n(self) -> int:
        return int(len(self.bar))


def typical_move(returns: pd.DataFrame, window: int = VOL_WINDOW, min_periods: int = MIN_WINDOW) -> pd.DataFrame:
    """Typical size of a bar's move: the median absolute move, scaled to a standard deviation.

    One freak bar does not change it, unlike a standard deviation.
    """
    return 1.4826 * returns.abs().rolling(window, min_periods=min_periods).median()


def impact_scores(bars: Bars, leader: str) -> tuple[np.ndarray, np.ndarray]:
    """Per bar: the leader's log return, and that return in multiples of its typical move over the bars before."""
    close = pd.Series(bars.close[:, bars.index(leader)])
    move = np.log(close).diff()
    typical = typical_move(move.to_frame())[0].shift(1)
    return move.to_numpy(), (move / typical).to_numpy()


def find(bars: Bars, leader: str, threshold: float) -> Events:
    """Every (impact bar, coin) pair with a full look-back, its inputs and its patterns."""
    b = bars.index(leader)
    coins = [j for j in range(len(bars.symbols)) if j != b]
    close, high, low = pd.DataFrame(bars.close), pd.DataFrame(bars.high), pd.DataFrame(bars.low)
    volume = pd.DataFrame(bars.quote_volume)
    log_close = np.log(close)
    move = log_close.diff()
    typical = typical_move(move)
    typical_before = typical.shift(1)
    lead_move, lead_typical = move[b], typical_before[b]
    score = (lead_move / lead_typical).to_numpy()
    with np.errstate(invalid="ignore"):
        direction = np.where(score >= threshold, 1, np.where(score <= -threshold, -1, 0))
    direction[:WARMUP] = 0
    rows = np.nonzero(direction)[0]
    usable = max(0, bars.n_bars - WARMUP)

    def at(frame: pd.DataFrame | pd.Series) -> np.ndarray:
        """Rows of the impact bars; a market-wide series is repeated for every coin."""
        values = frame.to_numpy()[rows]
        return values[:, coins] if values.ndim == 2 else np.repeat(values[:, None], len(coins), axis=1)

    d = at(pd.Series(direction)).astype(np.float64)

    # how the coin usually answers the leader, learned from the bars before this one
    mean_l, mean_c = lead_move.rolling(VOL_WINDOW).mean(), move.rolling(VOL_WINDOW).mean()
    cov = move.mul(lead_move, axis=0).rolling(VOL_WINDOW).mean() - mean_c.mul(mean_l, axis=0)
    var_l = (lead_move * lead_move).rolling(VOL_WINDOW).mean() - mean_l * mean_l
    var_c = (move * move).rolling(VOL_WINDOW).mean() - mean_c * mean_c
    beta = cov.div(var_l, axis=0).clip(-1.0, 4.0).shift(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = (cov / np.sqrt(var_c.mul(var_l, axis=0))).clip(-1.0, 1.0).shift(1)
    own = move - beta.mul(lead_move, axis=0)          # the part of the coin's move the leader does not explain
    own_typical = typical_move(own).shift(1)

    feats: dict[str, np.ndarray] = {}
    feats["impact_size"] = np.abs(at(pd.Series(score)))
    feats["direction"] = d
    feats["coin_move"] = d * at(move / typical_before)
    feats["lead"] = d * at(own / own_typical)
    feats["beta"], feats["corr"] = at(beta), at(corr)

    before = log_close.shift(1)
    for k in LOOKBACKS:
        past = before - log_close.shift(1 + k)
        scale = np.sqrt(k)
        feats[f"btc_trend_{k}"] = d * at(past[b] / (lead_typical * scale))
        feats[f"coin_trend_{k}"] = d * at(past / (typical_before * scale))
        if k in RELATIVE_LOOKBACKS:
            feats[f"rel_{k}"] = d * at((past - beta.mul(past[b], axis=0)) / (own_typical * scale))

    usual_volume = volume.rolling(VOL_WINDOW, min_periods=MIN_WINDOW).median().shift(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        surge = np.log(volume / usual_volume).replace([np.inf, -np.inf], np.nan).clip(-3.0, 5.0)
        liquidity = np.log(usual_volume.div(usual_volume[b], axis=0)).replace([np.inf, -np.inf], np.nan)
    feats["btc_volume"], feats["coin_volume"] = at(surge[b]), at(surge)
    recent = typical_move(move, SHORT_WINDOW, SHORT_WINDOW // 2)
    regime = (recent / typical).clip(0.0, 5.0)
    feats["btc_vol_regime"], feats["coin_vol_regime"] = at(regime[b]), at(regime)

    for k in (SHORT_WINDOW, VOL_WINDOW):
        top, bottom = high.rolling(k).max().shift(1), low.rolling(k).min().shift(1)
        with np.errstate(invalid="ignore", divide="ignore"):
            position = ((close - bottom) / (top - bottom)).clip(-0.5, 1.5)
        feats[f"btc_range_{k}"] = np.where(d > 0, at(position[b]), 1.0 - at(position[b]))
        feats[f"coin_range_{k}"] = np.where(d > 0, at(position), 1.0 - at(position))
    with np.errstate(invalid="ignore", divide="ignore"):
        location = ((close - low) / (high - low)).where(high > low, 0.5)
    feats["btc_close_loc"] = np.where(d > 0, at(location[b]), 1.0 - at(location[b]))
    feats["coin_close_loc"] = np.where(d > 0, at(location), 1.0 - at(location))

    ups = pd.Series((direction > 0).astype(np.float64)).rolling(RECENT_BARS).sum().shift(1)
    downs = pd.Series((direction < 0).astype(np.float64)).rolling(RECENT_BARS).sum().shift(1)
    feats["impacts_same"] = np.where(d > 0, at(ups), at(downs))
    feats["impacts_opposite"] = np.where(d > 0, at(downs), at(ups))

    known = np.isfinite(feats["coin_move"])
    counted = known.sum(axis=1)
    share = np.where(counted > 0, ((feats["coin_move"] > 0) & known).sum(axis=1) / np.maximum(counted, 1), np.nan)
    feats["breadth"] = np.repeat(share[:, None], len(coins), axis=1)
    feats["coin_rank"] = pd.DataFrame(feats["coin_move"]).rank(axis=1, pct=True).to_numpy()

    closes_at = bars.ts[rows] + bars.minutes * MS_PER_MINUTE
    angle = 2 * np.pi * ((closes_at % MS_PER_DAY) / MS_PER_DAY)
    weekday = ((closes_at // MS_PER_DAY) + 3) % 7      # 1 January 1970 was a Thursday; Monday is 0
    for name, values in (("hour_sin", np.sin(angle)), ("hour_cos", np.cos(angle)),
                         ("weekend", (weekday >= 5).astype(np.float64))):
        feats[name] = np.repeat(values[:, None], len(coins), axis=1)
    feats["liquidity"] = at(liquidity)

    unit = np.maximum(at(typical), MIN_UNIT)
    coin_ret, lead_ret = at(move), at(lead_move)
    stacked = np.stack([feats[name] for name in FEATURES], axis=2).astype(np.float64)
    stacked[~np.isfinite(stacked)] = np.nan
    ok = np.isfinite(stacked).all(axis=2) & np.isfinite(unit) & np.isfinite(coin_ret)
    row_of, col_of = np.nonzero(ok)
    x = stacked[row_of, col_of]
    value = {name: x[:, FEATURES.index(name)] for name in
             ("coin_move", "lead", "impact_size", "btc_volume", "btc_range_288", "btc_trend_48", "direction")}

    opposite = value["coin_move"] <= -0.5
    flags = {
        "opposite": opposite,
        "lagging": ~opposite & (value["lead"] <= -1.0),
        "in_step": ~opposite & (np.abs(value["lead"]) < 1.0),
        "ahead": ~opposite & (value["lead"] >= 1.0),
        "breakout": value["btc_range_288"] >= 1.0,
        "climax": (value["impact_size"] >= 2.0 * threshold) & (value["btc_volume"] >= np.log(3.0)),
        "snap_back": value["btc_trend_48"] <= -1.0,
        "trend_push": value["btc_trend_48"] >= 1.0,
    }
    up = value["direction"] > 0
    patterns = np.column_stack([flags[name] & (up if side == "up" else ~up)
                                for side in ("up", "down") for name in PATTERN_NAMES])

    return Events(
        timeframe=bars.timeframe, symbols=list(bars.symbols), leader=leader, threshold=float(threshold),
        bar=rows[row_of].astype(np.int64), col=np.asarray(coins, dtype=np.int64)[col_of],
        time_ms=(bars.ts[rows[row_of]] + bars.minutes * MS_PER_MINUTE).astype(np.int64),
        direction=value["direction"].astype(np.int8), unit=unit[row_of, col_of],
        coin_ret=coin_ret[row_of, col_of], lead_ret=lead_ret[row_of, col_of], features=x, patterns=patterns,
        impact_bars=int(len(rows)), usable_bars=int(usable),
    )


def add_outcomes(events: Events, minutes: Minutes, delay: int = 1) -> Events:
    """Fill in the entry of every event and the move that followed it.

    The entry is the close of the minute ``delay`` minutes after the impact bar closed. ``fwd``
    holds the log return from that entry to the close of the bar 1, 3, 6, 12 and 24 bars after
    the impact. Events whose horizon runs past the end of the data stay unanswered (NaN).
    """
    step = TIMEFRAMES[events.timeframe]
    entry_idx = (events.bar + 1) * step - 1 + int(delay)
    inside = entry_idx < minutes.n
    safe = np.where(inside, entry_idx, 0)
    entry = np.where(inside, minutes.close[safe, events.col].astype(np.float64), np.nan)
    fwd = np.full((events.n, len(HORIZONS)), np.nan)
    for i, horizon in enumerate(HORIZONS):
        exit_idx = (events.bar + 1 + horizon) * step - 1
        known = inside & (exit_idx < minutes.n) & (exit_idx > entry_idx)
        with np.errstate(invalid="ignore", divide="ignore"):
            fwd[known, i] = np.log(minutes.close[exit_idx[known], events.col[known]].astype(np.float64) / entry[known])
    reference = fwd[:, HORIZONS.index(REF_HORIZON)] * events.direction
    events.entry_idx, events.entry, events.fwd = entry_idx.astype(np.int64), entry, fwd
    events.follow = np.where(np.isfinite(reference), (reference > 0).astype(np.float64), np.nan)
    return events


def pattern_labels() -> dict[str, dict[str, str]]:
    """Plain names of the patterns, for reports and the screen."""
    what = {
        "lagging": ("the coin lags", "The coin moved clearly less than it usually does for a Bitcoin move of this size."),
        "in_step": ("the coin keeps pace", "The coin moved about as much as it usually does for a Bitcoin move of this size."),
        "ahead": ("the coin overshoots", "The coin moved clearly further than it usually does for a Bitcoin move of this size."),
        "opposite": ("the coin goes the other way", "The coin moved against Bitcoin by at least half its own typical move."),
        "breakout": ("a new extreme", f"Bitcoin closed beyond its highest or lowest price of the previous {VOL_WINDOW} bars."),
        "climax": ("an outsized move on heavy volume",
                   "The Bitcoin move was at least twice the impact threshold, on three times its usual volume."),
        "snap_back": ("against the trend", f"The Bitcoin move went against a clear trend over the previous {SHORT_WINDOW} bars."),
        "trend_push": ("with the trend", f"The Bitcoin move continued a clear trend over the previous {SHORT_WINDOW} bars."),
    }
    out = {}
    for side, lead in (("up", "Bitcoin jumps"), ("down", "Bitcoin drops")):
        for name, (label, text) in what.items():
            out[f"{side}_{name}"] = {"label": f"{lead}, {label}", "description": text, "impact": side, "kind": name}
    return out


def feature_labels() -> dict[str, str]:
    """What each input of the model measures, in plain words."""
    out = {
        "impact_size": "Size of the Bitcoin move",
        "direction": "Bitcoin jumped or dropped",
        "coin_move": "The coin's own move in the same bar",
        "lead": "Coin ahead of or behind its usual response",
        "beta": "How strongly the coin usually follows Bitcoin",
        "corr": "How closely the coin usually follows Bitcoin",
        "btc_volume": "Bitcoin volume against its usual",
        "coin_volume": "Coin volume against its usual",
        "btc_vol_regime": "Bitcoin: recent against usual volatility",
        "coin_vol_regime": "Coin: recent against usual volatility",
        "btc_close_loc": "Where Bitcoin closed inside the bar",
        "coin_close_loc": "Where the coin closed inside the bar",
        "impacts_same": "Earlier impacts the same way",
        "impacts_opposite": "Earlier impacts the other way",
        "breadth": "Share of coins that followed in the bar",
        "coin_rank": "The coin's move ranked among the coins",
        "hour_sin": "Time of day", "hour_cos": "Time of day (second part)",
        "weekend": "Weekend",
        "liquidity": "The coin's turnover against Bitcoin's",
    }
    for k in LOOKBACKS:
        out[f"btc_trend_{k}"] = f"Bitcoin's trend over the {k} bars before"
        out[f"coin_trend_{k}"] = f"The coin's trend over the {k} bars before"
    for k in RELATIVE_LOOKBACKS:
        out[f"rel_{k}"] = f"Coin against Bitcoin over the {k} bars before"
    for k in (SHORT_WINDOW, VOL_WINDOW):
        out[f"btc_range_{k}"] = f"Bitcoin's place in its {k}-bar range"
        out[f"coin_range_{k}"] = f"The coin's place in its {k}-bar range"
    return out
