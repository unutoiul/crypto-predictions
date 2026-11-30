"""Step 1, the study: how the selected coins respond when Bitcoin makes an impact.

For every timeframe and coin it measures how much of Bitcoin's move the coin made in the same
bar, how far it went on in the first minutes after the bar closed (the delay with which a coin
follows), and how far it went in Bitcoin's direction over the following bars from the entry.
This describes the whole period at once: it shows where to look, it is not yet a test. The
saved study fixes the coins, the period, the timeframes, the impact threshold and the entry
delay that training then uses.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from ..utils import MS_PER_DAY, base_asset, ms_to_iso, parse_date, utc_now
from . import delay, store
from .bars import BASES, TIMEFRAMES, Bars, Market, base_of, load_market
from .events import (BASE_PATTERNS, FAST_SECONDS, HORIZONS, PATTERN_KEYS, REF_HORIZON, WARMUP, Events, add_outcomes,
                     entry_delay_seconds, find, spread_of, typical_move)
from .stats import clustered_t

MIN_EVENT_BARS = 100     # bars after the warm-up a timeframe needs before it is studied
ONE_MINUTE_MAX_DAYS = 731  # two years of 1-minute bars for 14 coins peak at about 2.3 GB
ONE_SECOND_MAX_DAYS = 62   # a month of 1-second bars is 2.6 million rows a coin: two months for 8 coins need about 2 GB
MAX_DELAY_SECONDS = 240
MIN_CASES = 100          # cases behind a finding
FINDING_T = 2.0          # a hint is worth a sentence from two standard errors
CLEAR_T = 3.0            # ... and is called clear from three: about a hundred comparisons are made
MAX_FINDINGS = 12
TIMEFRAME_WORDS = {"1s": "1-second", "1m": "1-minute", "5m": "5-minute", "10m": "10-minute", "15m": "15-minute"}

LogFn = Callable[[str], None]
Progress = Callable[[float, str, str], None]


def clean_settings(raw: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    """Validated settings of a study: leader, coins, period, timeframes, impact threshold, entry delay."""
    leader = base_asset(raw.get("leader") or defaults.get("leader") or "BTC")
    coins = [c for c in dict.fromkeys(base_asset(s) for s in (raw.get("coins") or defaults.get("coins") or []))
             if c != leader]
    if not coins:
        raise ValueError("choose at least one coin besides the leader")
    timeframes = [tf for tf in TIMEFRAMES if tf in (raw.get("timeframes") or defaults.get("timeframes") or TIMEFRAMES)]
    if not timeframes:
        raise ValueError("choose at least one timeframe: " + ", ".join(TIMEFRAMES))
    start, end = parse_date(raw["start"]), parse_date(raw["end"])
    if end <= start:
        raise ValueError("the period must end after it starts")
    if "1s" in timeframes and (end - start).days > ONE_SECOND_MAX_DAYS:
        raise ValueError(f"1-second bars keep every second of every coin in memory: choose a period of up to "
                         f"{ONE_SECOND_MAX_DAYS} days with them, or leave them out for longer periods")
    if "1m" in timeframes and (end - start).days > ONE_MINUTE_MAX_DAYS:
        raise ValueError(f"1-minute bars keep every minute of every coin in memory: choose a period of up to "
                         f"{ONE_MINUTE_MAX_DAYS} days with them, or leave them out for longer periods")
    threshold = float(raw.get("threshold") or defaults.get("threshold") or 2.5)
    if not 1.0 <= threshold <= 10.0:
        raise ValueError("the impact threshold must be between 1 and 10 typical moves")
    # the entry delay in seconds; a whole number of base bars (minutes, unless 1-second bars are studied)
    given = raw if raw.get("delay_seconds") is not None or raw.get("delay_minutes") is not None else defaults
    delay = entry_delay_seconds(given)
    unit = BASES[base_of(timeframes)] // 1000
    if not 0 <= delay <= MAX_DELAY_SECONDS or delay % unit:
        raise ValueError(f"the entry delay must be between 0 and {MAX_DELAY_SECONDS} seconds"
                         + ("" if unit == 1 else ", in whole minutes unless 1-second bars are studied"))
    return {"leader": leader, "coins": coins, "start": start.isoformat(), "end": end.isoformat(),
            "timeframes": timeframes, "threshold": threshold, "delay_seconds": delay}


def events_of(market: Market, timeframe: str, settings: dict[str, Any]) -> Events | None:
    """The events of one timeframe with their outcomes; ``None`` when the period is too short for it."""
    bars = market.bars[timeframe]
    if bars.n_bars < WARMUP + MIN_EVENT_BARS:
        return None
    events = find(bars, settings["leader"], settings["threshold"])
    delay = entry_delay_seconds(settings) * 1000 // market.minutes.step_ms
    return add_outcomes(events, market.minutes, delay) if events.n else None


def _side_stats(events: Events, pick: np.ndarray, direction: int) -> dict[str, Any]:
    """What a group of events did in the impact bar and afterwards, measured in Bitcoin's direction."""
    n = int(pick.sum())
    out: dict[str, Any] = {"n": n, "same_bar": None, "leader_same_bar": None, "capture": None,
                           "moves": [None] * len(HORIZONS), "follow_rates": [None] * len(HORIZONS),
                           "t_stats": [None] * len(HORIZONS)}
    if n == 0:
        return out
    same = float(np.expm1(events.coin_ret[pick]).mean())
    lead = float(np.expm1(events.lead_ret[pick]).mean())
    out.update(same_bar=same, leader_same_bar=lead, capture=same / lead if lead else None)
    day = events.time_ms // MS_PER_DAY
    for i in range(len(HORIZONS)):
        known = pick & np.isfinite(events.fwd[:, i])
        if not known.any():
            continue
        signed = direction * np.expm1(events.fwd[known, i])
        out["moves"][i] = float(signed.mean())
        out["follow_rates"][i] = float((signed > 0).mean())
        out["t_stats"][i] = clustered_t(signed, day[known])
    return out


def _fast_stats(events: Events, pick: np.ndarray) -> dict[str, Any]:
    """How far a group of events went right after the impact bar closed, in Bitcoin's direction.

    ``same_bar`` is what the coins had already done inside the impact bar, ``moves`` what they
    added in the 1, 2, 3 and 5 minutes after it closed. No entry delay is in these numbers:
    they show what is there to catch, and how soon it is gone.
    """
    n = int(pick.sum())
    out: dict[str, Any] = {"n": n, "same_bar": None, "leader_same_bar": None,
                           "moves": [None] * events.after.shape[1], "t_stats": [None] * events.after.shape[1]}
    if n == 0:
        return out
    toward = events.direction[pick]
    out.update(same_bar=float((toward * np.expm1(events.coin_ret[pick])).mean()),
               leader_same_bar=float((toward * np.expm1(events.lead_ret[pick])).mean()))
    day = events.time_ms // MS_PER_DAY
    for i in range(events.after.shape[1]):
        known = pick & np.isfinite(events.after[:, i])
        if not known.any():
            continue
        signed = events.direction[known] * np.expm1(events.after[known, i])
        out["moves"][i] = float(signed.mean())
        out["t_stats"][i] = clustered_t(signed, day[known])
    return out


def response_groups(events: Events) -> dict[str, np.ndarray]:
    """The events sorted by what the coin did in the impact bar: behind, in step, ahead, the other way."""
    return {name: events.patterns[:, PATTERN_KEYS.index(f"up_{name}")] | events.patterns[:, PATTERN_KEYS.index(f"down_{name}")]
            for name in BASE_PATTERNS}


def study_timeframe(bars: Bars, events: Events, leader: str, base_ms: int = 60_000) -> dict[str, Any]:
    """Everything the study says about one timeframe; ``base_ms`` is the step of the path the outcomes were read on."""
    b = bars.index(leader)
    with np.errstate(invalid="ignore", divide="ignore"):
        move = np.diff(np.log(bars.close), axis=0)
    lead = move[:, b]
    days = max(1.0, events.usable_bars * bars.step_ms / MS_PER_DAY)
    up_bars = int(len(np.unique(events.bar[events.direction > 0])))
    down_bars = int(len(np.unique(events.bar[events.direction < 0])))
    lead_typical = typical_move(pd.DataFrame(lead), spread=spread_of(bars.timeframe))[0].to_numpy()
    out: dict[str, Any] = {
        "bars": bars.n_bars, "usable_bars": events.usable_bars, "events": events.n,
        "impacts": {"up": up_bars, "down": down_bars, "share": events.impact_bars / max(1, events.usable_bars),
                    "per_day": events.impact_bars / days},
        "leader_typical_move": float(np.nanmedian(lead_typical)),
        "leader_impact_move": float(np.median(np.abs(np.expm1(events.lead_ret)))) if events.n else None,
        "horizons": list(HORIZONS), "ref_horizon": REF_HORIZON,
        "all": {side: _side_stats(events, events.direction == d, d) for side, d in (("up", 1), ("down", -1))},
        # the first minutes after the bar closed: all cases, and by what the coin had done inside the bar
        "fast": {"seconds": list(FAST_SECONDS[base_ms]), "all": _fast_stats(events, np.ones(events.n, dtype=bool)),
                 "responses": {name: _fast_stats(events, pick) for name, pick in response_groups(events).items()}},
        "coins": {},
    }
    for j, symbol in enumerate(bars.symbols):
        if j == b:
            continue
        both = np.isfinite(move[:, j]) & np.isfinite(lead)
        info: dict[str, Any] = {"corr": None, "beta": None, "lag_corr": None, "typical_move": None}
        if both.sum() > 100:
            x, y = lead[both], move[both, j]
            info["corr"] = float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else None
            info["beta"] = float(np.cov(x, y)[0, 1] / x.var(ddof=1)) if x.var() > 0 else None
            later = np.isfinite(move[1:, j]) & np.isfinite(lead[:-1])
            if later.sum() > 100 and move[1:, j][later].std() > 0:
                info["lag_corr"] = float(np.corrcoef(lead[:-1][later], move[1:, j][later])[0, 1])
        mine = events.col == j
        if mine.any():
            info["typical_move"] = float(np.median(events.unit[mine]))
        for side, d in (("up", 1), ("down", -1)):
            info[side] = _side_stats(events, mine & (events.direction == d), d)
        info["fast"] = _fast_stats(events, mine)
        out["coins"][symbol] = info
    return out


def _percent(value: float) -> str:
    return f"{value * 100:+.2f}%"


def findings(timeframes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The clearest things the study saw, strongest first, each as one plain sentence."""
    ref = HORIZONS.index(REF_HORIZON)
    found = []
    for tf, info in timeframes.items():
        for symbol, coin in info["coins"].items():
            for side, word in (("up", "jump"), ("down", "drop")):
                stats = coin[side]
                t, move, rate = stats["t_stats"][ref], stats["moves"][ref], stats["follow_rates"][ref]
                if stats["n"] < MIN_CASES or t is None or abs(t) < FINDING_T:
                    continue
                price_move = move if side == "up" else -move     # what the coin's price did
                text = (f"After a Bitcoin {word} on {TIMEFRAME_WORDS[tf]} bars, {symbol} moved {_percent(price_move)} "
                        f"on average over the next {REF_HORIZON} bars, "
                        + ("the same way as Bitcoin" if move > 0 else "against Bitcoin's move")
                        + f"; it went Bitcoin's way in {rate:.0%} of {stats['n']:,} cases.")
                found.append({"timeframe": tf, "coin": symbol, "impact": side,
                              "kind": "continues" if move > 0 else "turns back", "move": move, "follow_rate": rate,
                              "n": stats["n"], "t_stat": t, "strength": "clear" if abs(t) >= CLEAR_T else "hint",
                              "text": text})
    return sorted(found, key=lambda item: -abs(item["t_stat"]))[:MAX_FINDINGS]


def run(raw_settings: dict[str, Any], defaults: dict[str, Any], *, base: Path | None = None,
        data_store: Path | None = None, log: LogFn = lambda _: None,
        progress: Progress = lambda *_: None) -> dict[str, Any]:
    """Load the bars, study every timeframe and save the result. Returns the saved document."""
    started = time.perf_counter()
    settings = clean_settings(raw_settings, defaults)
    symbols = [settings["leader"]] + settings["coins"]
    progress(0.03, "loading bars", f"{len(symbols)} coins")
    market = load_market(symbols, settings["start"], settings["end"], settings["timeframes"], store=data_store)
    log(f"{market.minutes.n:,} {'one-second' if market.base == '1s' else 'one-minute'} bars for {', '.join(symbols)}: "
        f"{ms_to_iso(market.start_ms)} to {ms_to_iso(market.end_ms)}")
    timeframes: dict[str, dict[str, Any]] = {}
    skipped = []
    for i, tf in enumerate(settings["timeframes"]):
        progress(0.1 + 0.85 * i / len(settings["timeframes"]), "studying", f"{tf} bars")
        events = events_of(market, tf, settings)
        if events is None:
            skipped.append(tf)
            log(f"{tf}: the period is too short (it needs {WARMUP + MIN_EVENT_BARS} bars)")
            continue
        info = study_timeframe(market.bars[tf], events, settings["leader"], market.minutes.step_ms)
        timeframes[tf] = info
        log(f"{tf}: {info['impacts']['up'] + info['impacts']['down']:,} impacts "
            f"({info['impacts']['share']:.1%} of bars, {info['impacts']['per_day']:.1f} a day), {events.n:,} cases")
        first, behind = info["fast"]["all"]["moves"][0], info["fast"]["responses"]["lagging"]["moves"][0]
        if first is not None and behind is not None:
            log(f"{tf}: in the {'second' if market.base == '1s' else 'minute'} after an impact bar closed the coins moved {first * 100:+.3f}% further "
                f"Bitcoin's way; the ones that had lagged behind in the bar, {behind * 100:+.3f}%")
    if not timeframes:
        raise ValueError("the period is too short for any of the chosen timeframes")
    progress(0.96, "studying", "how late each coin follows, " + ("second by second" if market.base == "1s" else "minute by minute"))
    late = delay.structure(market, settings["leader"], settings["start"], settings["end"], store=data_store)
    if late["late"]:
        log("follow Bitcoin late: " + ", ".join(
            f"{name} ({late['coins'][name]['late_share']:.0%} of its following comes after the same {late['unit']})"
            for name in late["late"]))
    else:
        log(f"no coin follows Bitcoin late: each makes its move in the same {late['unit']}. The delay is found in the "
            "least-traded coins")
    found = findings(timeframes)
    clear = [item for item in found if item["strength"] == "clear"]
    for item in clear[:5]:
        log(item["text"])
    if not clear:
        log(f"no coin moved reliably one way after an impact ({len(found)} weak hints)")
    document = {
        "id": store.new_id("analysis", base), "kind": "analysis",
        "created_at": utc_now().isoformat(timespec="seconds"),
        "settings": {**settings, "timeframes": list(timeframes)},
        "data": {"start_ms": market.start_ms, "end_ms": market.end_ms, "minutes": market.minutes.n, "base": market.base,
                 "quality": market.quality, "skipped_timeframes": skipped},
        "timeframes": timeframes, "findings": found, "delay": late,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }
    document["summary"] = {
        "leader": settings["leader"], "coins": settings["coins"], "start": settings["start"],
        "end": ms_to_iso(market.end_ms - 60_000)[:10], "timeframes": list(timeframes),
        "threshold": settings["threshold"], "delay_seconds": settings["delay_seconds"],
        "impacts": sum(v["impacts"]["up"] + v["impacts"]["down"] for v in timeframes.values()),
        "cases": sum(v["events"] for v in timeframes.values()), "findings": len(found),
        "clear_findings": sum(item["strength"] == "clear" for item in found), "late_coins": late["late"],
        "headline": found[0]["text"] if found and found[0]["strength"] == "clear"
        else "No coin moved reliably one way after a Bitcoin impact.",
    }
    store.save("analysis", document, base)
    progress(1.0, "done", "")
    return document
