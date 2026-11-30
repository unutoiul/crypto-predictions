"""Bitcoin impacts: what every coin was doing when one happened, and what followed.

An *impact* is a bar in which the leader moved at least ``threshold`` times its typical bar
move. Every coin at every impact is one *event*. An event carries

* inputs known when the bar closed (how far the coin followed, the trend before, volume, ...),
  all measured in Bitcoin's direction so that jumps and drops teach the same model;
* the named patterns it belongs to;
* what happened next, measured from an entry ``delay`` minutes after the bar closed;
* how far the coin went in the first minutes after the bar closed, whatever the entry delay:
  coins follow Bitcoin fast, and this is where a late follower shows.

Timing: everything in the inputs is known at the close of the impact bar. The entry price is
the close of the minute ``delay`` minutes later, so a result never assumes a fill at a price
that was already gone when the signal could be seen. A trade is held for a number of bars
counted from that entry, the same clock the strategy builder and the live read-out use.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from typing import Any

from ..utils import MS_PER_DAY
from .bars import Bars, Minutes

VOL_WINDOW = 288      # bars behind every "typical": a day of 5-minute bars, twelve days of hourly bars
MIN_WINDOW = 96
SHORT_WINDOW = 48
LOOKBACKS = (3, 12, 48, 288)
RELATIVE_LOOKBACKS = (12, 48, 288)
RECENT_BARS = 12
WARMUP = 2 * VOL_WINDOW        # bars before the first event: every input then has its full look-back
HORIZONS = (1, 3, 6, 12, 24)   # bars after the entry at which the move is read
REF_HORIZON = 12               # the horizon the percentages are about: an hour on 5-minute bars, half a day on hourly bars
# seconds after the impact bar closed at which the first response is read, by the stored bar length of the run
FAST_SECONDS = {60_000: (60, 120, 180, 300), 1_000: (1, 2, 3, 5, 10, 30, 60, 300)}
FAST_MINUTES = tuple(s // 60 for s in FAST_SECONDS[60_000])   # the one-minute reading, in minutes


def entry_delay_seconds(settings: dict[str, Any]) -> int:
    """Seconds between the close of the impact bar and the entry, from the settings of a study.

    Studies saved before one-second bars gave the delay in minutes.
    """
    if settings.get("delay_seconds") is not None:
        return int(settings["delay_seconds"])
    return 60 * int(settings.get("delay_minutes", 1))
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
    # log return from the close of the impact bar to FAST_MINUTES later: no entry delay in it
    after: np.ndarray = field(default_factory=lambda: np.empty((0, len(FAST_MINUTES))))

    @property
    def n(self) -> int:
        return int(len(self.bar))


# Inside one second a price mostly does not move, and when it does it is by a tick: the median
# one-second move is a hundredth of a basis point and says nothing about what a large move is.
# So the usual move of a one-second bar is read off the moves over this many bars (a minute)
# and scaled down by the square root of time.
SPREAD = {"1s": 60}


def spread_of(timeframe: str) -> int:
    """Over how many bars the usual move of ``timeframe`` is measured before it is scaled to one bar."""
    return SPREAD.get(timeframe, 1)


def typical_move(returns: pd.DataFrame, window: int = VOL_WINDOW, min_periods: int = MIN_WINDOW,
                 spread: int = 1) -> pd.DataFrame:
    """Typical size of a bar's move: the median absolute move, scaled to a standard deviation.

    One freak bar does not change it, unlike a standard deviation. Where most bars do not move
    at all (seconds of a quiet market) the mean absolute move stands in: see ``_series_typical``.
    """
    return returns.apply(lambda column: _series_typical(column, window, min_periods, spread))


def impact_scores(bars: Bars, leader: str) -> tuple[np.ndarray, np.ndarray]:
    """Per bar: the leader's log return, and that return in multiples of its typical move over the bars before.

    The same numbers ``find`` goes by: an impact is a bar whose score reaches the threshold.
    """
    close = pd.Series(bars.close[:, bars.index(leader)].astype(np.float64))
    move = np.log(close).diff()
    typical = _series_typical(move, spread=spread_of(bars.timeframe)).shift(1)
    return move.to_numpy(), (move / typical.where(typical > 0)).to_numpy()


def _series_typical(move: pd.Series, window: int = VOL_WINDOW, min_periods: int = MIN_WINDOW,
                    spread: int = 1) -> pd.Series:
    """Typical size of a bar's move: the median absolute move, scaled to a standard deviation.

    With ``spread`` above 1 the moves over ``spread`` bars are measured, over ``spread`` times
    the window, and the result is scaled to one bar (see ``SPREAD``). A coin that stands still
    most of the time has a median move of zero even so: its typical move is then taken from the
    mean absolute move instead, scaled like the median.
    """
    size = (move if spread == 1 else move.rolling(spread).sum()).abs()
    rolling = size.rolling(window * spread, min_periods=min_periods * spread)
    typical = 1.4826 * rolling.median()
    typical = typical.where(typical > 0, 1.2533 * rolling.mean())
    return typical if spread == 1 else typical / np.sqrt(spread)


def _usual(volume: pd.Series) -> pd.Series:
    """Usual turnover of a bar over the bars before; the mean where the median is zero (most bars without a trade)."""
    rolling = volume.rolling(VOL_WINDOW, min_periods=MIN_WINDOW)
    usual = rolling.median()
    return usual.where(usual > 0, rolling.mean()).shift(1)


def _surge(volume: pd.Series, usual: pd.Series) -> pd.Series:
    """Turnover of a bar against the usual, as a log ratio between -3 and 5.

    A bar without a trade is at the bottom of the range, not unknown: a coin that did not trade
    while Bitcoin jumped is the late follower, and its case must not be dropped for it.
    """
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.log(volume / usual)
    return ratio.clip(-3.0, 5.0).where(usual > 0)


def _range_position(close: pd.Series, high: pd.Series, low: pd.Series, k: int) -> pd.Series:
    """Where the close sits in the range of the ``k`` bars before: 0 at the low, 1 at the high."""
    top, bottom = high.rolling(k).max().shift(1), low.rolling(k).min().shift(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        position = ((close - bottom) / (top - bottom)).clip(-0.5, 1.5)
    # a price that did not move over the bars before has no range: the close is taken to sit in its middle
    return position.where(top > bottom, (0.5 + np.sign(close - bottom)).clip(-0.5, 1.5).where(top.notna() & bottom.notna()))


def _close_location(close: pd.Series, high: pd.Series, low: pd.Series) -> pd.Series:
    with np.errstate(invalid="ignore", divide="ignore"):
        return ((close - low) / (high - low)).where(high > low, 0.5)


def find(bars: Bars, leader: str, threshold: float) -> Events:
    """Every (impact bar, coin) pair with a full look-back, its inputs and its patterns.

    The leader's series are computed once; each coin's series are then computed one coin at a
    time and only their values at the impact bars are kept. Memory therefore grows with the
    number of bars, not with bars times coins, which is what lets 1-minute bars cover years.
    """
    b = bars.index(leader)
    coins = [j for j in range(len(bars.symbols)) if j != b]

    def column(values: np.ndarray, j: int) -> pd.Series:
        return pd.Series(values[:, j].astype(np.float64))     # one-second bars are stored in 32 bits

    # ---- the leader, once
    l_close, l_high, l_low = column(bars.close, b), column(bars.high, b), column(bars.low, b)
    l_volume = column(bars.quote_volume, b)
    l_log = np.log(l_close)
    lead_move = l_log.diff()
    spread = spread_of(bars.timeframe)
    l_typical = _series_typical(lead_move, spread=spread)
    lead_typical = l_typical.shift(1)
    # on one-second bars Bitcoin can stand still for most of a quiet stretch: with no usual move there is no impact
    score = (lead_move / lead_typical.where(lead_typical > 0)).to_numpy()
    with np.errstate(invalid="ignore"):
        direction = np.where(score >= threshold, 1, np.where(score <= -threshold, -1, 0))
    direction[:WARMUP] = 0
    rows = np.nonzero(direction)[0]
    usable = max(0, bars.n_bars - WARMUP)
    n_rows, n_coins = len(rows), len(coins)

    def wide(values: np.ndarray) -> np.ndarray:
        """A leader or market-wide value at the impact bars, repeated for every coin."""
        return np.repeat(np.asarray(values, dtype=np.float64)[rows][:, None], n_coins, axis=1)

    d = wide(direction)
    mean_l = lead_move.rolling(VOL_WINDOW).mean()
    var_l = (lead_move * lead_move).rolling(VOL_WINDOW).mean() - mean_l * mean_l
    l_before = l_log.shift(1)
    l_past = {k: l_before - l_log.shift(1 + k) for k in LOOKBACKS}
    l_usual_volume = _usual(l_volume)
    l_surge = _surge(l_volume, l_usual_volume)
    l_regime = (_series_typical(lead_move, SHORT_WINDOW, SHORT_WINDOW // 2, spread) / l_typical).clip(0.0, 5.0)

    feats: dict[str, np.ndarray] = {}
    feats["impact_size"] = np.abs(wide(score))
    feats["direction"] = d
    for k in LOOKBACKS:
        feats[f"btc_trend_{k}"] = d * wide(l_past[k] / (lead_typical * np.sqrt(k)))
    feats["btc_volume"] = wide(l_surge)
    feats["btc_vol_regime"] = wide(l_regime)
    for k in (SHORT_WINDOW, VOL_WINDOW):
        position = wide(_range_position(l_close, l_high, l_low, k))
        feats[f"btc_range_{k}"] = np.where(d > 0, position, 1.0 - position)
    location = wide(_close_location(l_close, l_high, l_low))
    feats["btc_close_loc"] = np.where(d > 0, location, 1.0 - location)

    # ---- every coin, one at a time: only the values at the impact bars are kept
    per_coin = ["coin_move", "lead", "beta", "corr"] + [f"coin_trend_{k}" for k in LOOKBACKS] \
        + [f"rel_{k}" for k in RELATIVE_LOOKBACKS] + ["coin_volume", "coin_vol_regime", "liquidity",
                                                       "coin_close_loc"] + [f"coin_range_{k}" for k in (SHORT_WINDOW, VOL_WINDOW)]
    for name in per_coin:
        feats[name] = np.full((n_rows, n_coins), np.nan)
    unit, coin_ret = np.full((n_rows, n_coins), np.nan), np.full((n_rows, n_coins), np.nan)
    sign = d[:, 0] if n_coins else np.empty(0)
    for c, j in enumerate(coins):
        close, high, low = column(bars.close, j), column(bars.high, j), column(bars.low, j)
        volume = column(bars.quote_volume, j)
        log_close = np.log(close)
        move = log_close.diff()
        typical = _series_typical(move, spread=spread)
        typical_before = typical.shift(1)
        # how the coin usually answers the leader, learned from the bars before this one
        mean_c = move.rolling(VOL_WINDOW).mean()
        cov = (move * lead_move).rolling(VOL_WINDOW).mean() - mean_c * mean_l
        var_c = (move * move).rolling(VOL_WINDOW).mean() - mean_c * mean_c
        beta = (cov / var_l).clip(-1.0, 4.0).shift(1)
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = (cov / np.sqrt(var_c * var_l)).clip(-1.0, 1.0).shift(1)
        own = move - beta * lead_move          # the part of the coin's move the leader does not explain
        own_typical = _series_typical(own, spread=spread).shift(1)

        def at(series: pd.Series) -> np.ndarray:
            return series.to_numpy(dtype=np.float64)[rows]

        feats["coin_move"][:, c] = sign * at(move / typical_before)
        feats["lead"][:, c] = sign * at(own / own_typical)
        feats["beta"][:, c], feats["corr"][:, c] = at(beta), at(corr)
        before = log_close.shift(1)
        for k in LOOKBACKS:
            past = before - log_close.shift(1 + k)
            feats[f"coin_trend_{k}"][:, c] = sign * at(past / (typical_before * np.sqrt(k)))
            if k in RELATIVE_LOOKBACKS:
                feats[f"rel_{k}"][:, c] = sign * at((past - beta * l_past[k]) / (own_typical * np.sqrt(k)))
        usual_volume = _usual(volume)
        feats["coin_volume"][:, c] = at(_surge(volume, usual_volume))
        with np.errstate(invalid="ignore", divide="ignore"):
            feats["liquidity"][:, c] = at(np.log(usual_volume / l_usual_volume).replace([np.inf, -np.inf], np.nan))
        feats["coin_vol_regime"][:, c] = at((_series_typical(move, SHORT_WINDOW, SHORT_WINDOW // 2, spread) / typical).clip(0.0, 5.0))
        for k in (SHORT_WINDOW, VOL_WINDOW):
            position = at(_range_position(close, high, low, k))
            feats[f"coin_range_{k}"][:, c] = np.where(sign > 0, position, 1.0 - position)
        location = at(_close_location(close, high, low))
        feats["coin_close_loc"][:, c] = np.where(sign > 0, location, 1.0 - location)
        unit[:, c], coin_ret[:, c] = at(typical), at(move)

    ups = pd.Series((direction > 0).astype(np.float64)).rolling(RECENT_BARS).sum().shift(1)
    downs = pd.Series((direction < 0).astype(np.float64)).rolling(RECENT_BARS).sum().shift(1)
    feats["impacts_same"] = np.where(d > 0, wide(ups), wide(downs))
    feats["impacts_opposite"] = np.where(d > 0, wide(downs), wide(ups))

    known = np.isfinite(feats["coin_move"])
    counted = known.sum(axis=1)
    share = np.where(counted > 0, ((feats["coin_move"] > 0) & known).sum(axis=1) / np.maximum(counted, 1), np.nan)
    feats["breadth"] = np.repeat(share[:, None], n_coins, axis=1)
    feats["coin_rank"] = pd.DataFrame(feats["coin_move"]).rank(axis=1, pct=True).to_numpy()

    closes_at = bars.ts[rows] + bars.step_ms
    angle = 2 * np.pi * ((closes_at % MS_PER_DAY) / MS_PER_DAY)
    weekday = ((closes_at // MS_PER_DAY) + 3) % 7      # 1 January 1970 was a Thursday; Monday is 0
    for name, values in (("hour_sin", np.sin(angle)), ("hour_cos", np.cos(angle)),
                         ("weekend", (weekday >= 5).astype(np.float64))):
        feats[name] = np.repeat(values[:, None], n_coins, axis=1)

    unit = np.maximum(unit, MIN_UNIT)
    lead_ret = wide(lead_move)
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
        time_ms=(bars.ts[rows[row_of]] + bars.step_ms).astype(np.int64),
        direction=value["direction"].astype(np.int8), unit=unit[row_of, col_of],
        coin_ret=coin_ret[row_of, col_of], lead_ret=lead_ret[row_of, col_of], features=x, patterns=patterns,
        impact_bars=int(len(rows)), usable_bars=int(usable),
    )


def add_outcomes(events: Events, minutes: Minutes, delay: int = 1) -> Events:
    """Fill in the entry of every event and the move that followed it.

    ``delay`` is in steps of the path: minutes on a one-minute base, seconds on a one-second
    base. The entry is the close of the step ``delay`` steps after the impact bar closed. ``fwd``
    holds the log return from that entry to 1, 3, 6, 12 and 24 bars later: a trade held for that
    many bars, on the clock the strategy builder uses. ``after`` holds the log return from the
    close of the impact bar itself to the first seconds or minutes later (``FAST_SECONDS``).
    Events whose horizon runs past the end of the data stay unanswered (NaN).
    """
    step = minutes.steps(events.timeframe)
    close_idx = (events.bar + 1) * step - 1          # the step of the path in which the impact bar closed
    entry_idx = close_idx + int(delay)

    def price(idx: np.ndarray, known: np.ndarray) -> np.ndarray:
        return minutes.close[idx[known], events.col[known]].astype(np.float64)

    inside = entry_idx < minutes.n
    entry = np.full(events.n, np.nan)
    entry[inside] = price(entry_idx, inside)
    fwd = np.full((events.n, len(HORIZONS)), np.nan)
    for i, horizon in enumerate(HORIZONS):
        exit_idx = entry_idx + horizon * step
        known = exit_idx < minutes.n
        with np.errstate(invalid="ignore", divide="ignore"):
            fwd[known, i] = np.log(price(exit_idx, known) / entry[known])
    seen = close_idx < minutes.n
    at_close = np.full(events.n, np.nan)
    at_close[seen] = price(close_idx, seen)
    fast = [seconds * 1000 // minutes.step_ms for seconds in FAST_SECONDS[minutes.step_ms]]
    after = np.full((events.n, len(fast)), np.nan)
    for i, k in enumerate(fast):
        known = close_idx + k < minutes.n
        with np.errstate(invalid="ignore", divide="ignore"):
            after[known, i] = np.log(price(close_idx + k, known) / at_close[known])
    reference = fwd[:, HORIZONS.index(REF_HORIZON)] * events.direction
    events.entry_idx, events.entry, events.fwd, events.after = entry_idx.astype(np.int64), entry, fwd, after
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
