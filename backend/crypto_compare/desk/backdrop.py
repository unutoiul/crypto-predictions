"""Market backdrop: the conditions around a trade, read the way a desk reads them every morning.

Each gauge answers one question (is Bitcoin trending, are most coins rising with it, is leverage
crowded, is the dollar squeezing risk assets, ...) and is classed as a tailwind, neutral or a
headwind for alt-coins by a fixed rule of thumb. The rules are conventions, not fitted to the
data, so the module also reports what followed each kind of backdrop in the stored history: a
score that never separated good weeks from bad says so.

Everything works on one value per UTC day. Nothing here touches the network.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .bars import HOUR_MS, HourPanel
from .forecast import LEADERS

DAY_MS = 86_400_000
SCORE_CUT = 2          # score at or above +2: tailwinds; at or below -2: headwinds
LOOKAHEAD_DAYS = 7     # the backdrop is judged by the following week
MIN_GROUP_DAYS = 20

Points = list[tuple[int, float]]


@dataclass
class Daily:
    """One value per UTC day for every input; ``NaN`` where a source has nothing yet."""

    ts: np.ndarray                               # start of each day, epoch ms
    btc: np.ndarray                              # Bitcoin's close
    alts: np.ndarray                             # ``[days, coins]`` closes of the followed alt-coins
    series: dict[str, np.ndarray] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)   # latest readings that have no usable history


def daily_closes(panel: HourPanel) -> tuple[np.ndarray, np.ndarray]:
    """Last price of every UTC day (the day in progress ends at the latest closed hour)."""
    day = (panel.ts + HOUR_MS - 1) // DAY_MS           # the day in which each hour closes
    days = np.arange(day[0], day[-1] + 1)
    closes = np.full((len(days), len(panel.symbols)), np.nan)
    last_row = np.searchsorted(day, days, side="right") - 1
    closes[:] = panel.close[last_row]
    return days * DAY_MS, closes


def align(day_ts: np.ndarray, points: Points) -> np.ndarray:
    """The latest observation at or before the end of each day."""
    out = np.full(len(day_ts), np.nan)
    if not points:
        return out
    times = np.array([p[0] for p in points], dtype=np.int64)
    values = np.array([p[1] for p in points], dtype=np.float64)
    order = np.argsort(times)
    times, values = times[order], values[order]
    at = np.searchsorted(times, day_ts + DAY_MS - 1, side="right") - 1
    out[at >= 0] = values[at[at >= 0]]
    return out


def assemble(panel: HourPanel, sources: dict[str, Points], context: dict[str, Any] | None = None) -> Daily:
    """Put the stored hourly bars and the fetched series on one daily calendar."""
    day_ts, closes = daily_closes(panel)
    lead = panel.symbols.index(LEADERS[0])
    others = [j for j, s in enumerate(panel.symbols) if s not in LEADERS]
    series = {name: align(day_ts, points) for name, points in sources.items()}
    if "funding" in sources:  # funding is paid every eight hours: use each day's average
        series["funding"] = _daily_mean(day_ts, sources["funding"])
    return Daily(day_ts, closes[:, lead], closes[:, others], series, context or {})


def _daily_mean(day_ts: np.ndarray, points: Points) -> np.ndarray:
    out = np.full(len(day_ts), np.nan)
    if not points:
        return out
    idx = (np.array([p[0] for p in points], dtype=np.int64) - day_ts[0]) // DAY_MS
    values = np.array([p[1] for p in points], dtype=np.float64)
    ok = (idx >= 0) & (idx < len(day_ts))
    sums, counts = np.bincount(idx[ok], weights=values[ok], minlength=len(day_ts)), np.bincount(idx[ok], minlength=len(day_ts))
    out[counts > 0] = sums[counts > 0] / counts[counts > 0]
    return out


# --------------------------------------------------------------------------- the gauges
def _window(values: np.ndarray, i: int, days: int) -> np.ndarray | None:
    """The ``days`` values ending at day ``i``, or ``None`` when any is missing."""
    if i - days + 1 < 0:
        return None
    part = values[i - days + 1:i + 1]
    return part if np.isfinite(part).all() else None


def _change(values: np.ndarray, i: int, days: int) -> float | None:
    if i - days < 0 or not (np.isfinite(values[i]) and np.isfinite(values[i - days])) or values[i - days] == 0:
        return None
    return float(values[i] / values[i - days] - 1.0)


def _state(value: float, *, good_above: float | None = None, bad_above: float | None = None,
           good_below: float | None = None, bad_below: float | None = None) -> str:
    if (good_above is not None and value > good_above) or (good_below is not None and value < good_below):
        return "tailwind"
    if (bad_above is not None and value > bad_above) or (bad_below is not None and value < bad_below):
        return "headwind"
    return "neutral"


def btc_trend(d: Daily, i: int):
    short, long = _window(d.btc, i, 50), _window(d.btc, i, 200)
    if short is None or long is None:
        return None
    price, gap = d.btc[i], float(d.btc[i] / long.mean() - 1.0)
    state = "tailwind" if price > short.mean() and price > long.mean() else \
        "headwind" if price < short.mean() and price < long.mean() else "neutral"
    return gap, state, f"{gap:+.0%} against its 200-day average"


def breadth(d: Daily, i: int):
    if i < 49:
        return None
    part = d.alts[i - 49:i + 1]
    known = np.isfinite(part).all(axis=0)
    if known.sum() < 3:
        return None
    share = float((part[-1, known] > part[:, known].mean(axis=0)).mean())
    return share, _state(share, good_above=0.6, bad_below=0.4), f"{share:.0%} of coins above their 50-day average"


def alts_vs_btc(d: Daily, i: int):
    lead = _change(d.btc, i, 30)
    if lead is None:
        return None
    with np.errstate(invalid="ignore", divide="ignore"):
        moves = d.alts[i] / d.alts[i - 30] - 1.0
    moves = moves[np.isfinite(moves)]
    if len(moves) < 3:
        return None
    gap = float(np.median(moves) - lead)
    return gap, _state(gap, good_above=0.05, bad_below=-0.05), f"{gap * 100:+.0f} points against Bitcoin over 30 days"


def _monthly_vol(d: Daily) -> np.ndarray:
    """Bitcoin's volatility over the 30 days ending on each day, as a yearly rate (computed once per calendar)."""
    if "monthly_vol" not in d.context:
        moves = np.diff(np.log(d.btc), prepend=np.nan)
        out = np.full(len(d.btc), np.nan)
        for i in range(30, len(d.btc)):
            part = moves[i - 29:i + 1]
            if np.isfinite(part).all():
                out[i] = part.std() * math.sqrt(365)
        d.context["monthly_vol"] = out
    return d.context["monthly_vol"]


def btc_volatility(d: Daily, i: int):
    vol = _monthly_vol(d)
    if i < 120 or not np.isfinite(vol[i]):
        return None
    past = vol[max(30, i - 364):i + 1]
    past = past[np.isfinite(past)]
    current, rank = float(vol[i]), float(np.mean(past <= vol[i]))
    return current, _state(rank, bad_above=0.8), f"{current:.0%} a year, higher than on {rank:.0%} of days in the past year"


def funding(d: Daily, i: int):
    week = _window(d.series.get("funding", np.array([])), i, 7) if "funding" in d.series else None
    if week is None:
        return None
    yearly = float(week.mean() * 3 * 365)
    return yearly, _state(yearly, good_below=0.0, bad_above=0.25), f"{yearly:+.0%} a year paid by longs"


def fear_greed(d: Daily, i: int):
    value = d.series.get("fear_greed", np.full(i + 1, np.nan))[i]
    if not np.isfinite(value):
        return None
    words = "extreme fear" if value <= 25 else "fear" if value < 45 else "greed" if value > 55 else "neutral"
    words = "extreme greed" if value >= 75 else words
    return float(value), _state(value, good_below=25.01, bad_above=74.99), f"{value:.0f} of 100 ({words})"


def stablecoins(d: Daily, i: int):
    move = _change(d.series.get("stablecoins", np.full(i + 1, np.nan)), i, 30)
    if move is None:
        return None
    return move, _state(move, good_above=0.01, bad_below=-0.01), f"{move:+.1%} in 30 days"


def dollar(d: Daily, i: int):
    move = _change(d.series.get("dollar", np.full(i + 1, np.nan)), i, 28)
    if move is None:
        return None
    return move, _state(move, good_below=-0.015, bad_above=0.015), f"{move:+.1%} in four weeks"


def stocks(d: Daily, i: int):
    values = d.series.get("stocks", np.full(i + 1, np.nan))
    average, move = _window(values, i, 70), _change(values, i, 28)
    if average is None or move is None:
        return None
    above = values[i] > average.mean()
    state = "tailwind" if above and move > 0 else "headwind" if not above and move < 0 else "neutral"
    return move, state, f"{move:+.1%} in four weeks, {'above' if above else 'below'} its 10-week average"


def yields(d: Daily, i: int):
    values = d.series.get("yields", np.full(i + 1, np.nan))
    if i < 28 or not (np.isfinite(values[i]) and np.isfinite(values[i - 28])):
        return None
    move = float(values[i] - values[i - 28])
    return move, _state(move, good_below=-0.25, bad_above=0.25), f"{values[i]:.2f}%, {move:+.2f} points in four weeks"


def vix(d: Daily, i: int):
    value = d.series.get("vix", np.full(i + 1, np.nan))[i]
    if not np.isfinite(value):
        return None
    return float(value), _state(value, good_below=16, bad_above=25), f"{value:.0f}"


Rule = Callable[[Daily, int], tuple[float, str, str] | None]

# key, label, group, rule, why it matters
GAUGES: list[tuple[str, str, str, Rule, str]] = [
    ("btc_trend", "Bitcoin trend", "Crypto market", btc_trend,
     "Alt-coins rarely hold a rally while Bitcoin trades below both its 50-day and 200-day averages."),
    ("breadth", "Breadth", "Crypto market", breadth,
     "A rise carried by most coins is sturdier than one carried by a few."),
    ("alts_vs_btc", "Alt-coins against Bitcoin", "Crypto market", alts_vs_btc,
     "When the typical coin lags Bitcoin, money is hiding in the largest asset."),
    ("btc_volatility", "Bitcoin volatility", "Risk and positioning", btc_volatility,
     "Unusually large daily swings mean wider stops and smaller positions for the same risk."),
    ("funding", "Funding rate (BTC perpetual)", "Risk and positioning", funding,
     "High funding means crowded leveraged longs, the fuel of liquidation cascades. Negative funding means the crowd is short."),
    ("fear_greed", "Fear & Greed index", "Risk and positioning", fear_greed,
     "Read against the crowd: extreme greed has marked poor entries, extreme fear better ones."),
    ("stablecoins", "Stablecoin supply", "Risk and positioning", stablecoins,
     "Growing stablecoin supply is new money that can buy; shrinking supply is money leaving."),
    ("dollar", "US dollar index", "Macro", dollar,
     "A rising dollar tightens conditions for every risk asset, crypto included."),
    ("stocks", "S&P 500", "Macro", stocks,
     "Crypto has traded as a risk asset: it rarely rallies while stocks are in a downtrend."),
    ("yields", "US 10-year yield", "Macro", yields,
     "Fast-rising yields pull money out of speculative assets."),
    ("vix", "Stock-market fear (VIX)", "Macro", vix,
     "Above 25, funds are cutting risk everywhere."),
]


def read(d: Daily, i: int | None = None) -> list[dict[str, Any]]:
    """Every gauge on day ``i`` (the latest by default); a gauge without data is left out."""
    i = len(d.ts) - 1 if i is None else i
    out = []
    for key, label, group, rule, why in GAUGES:
        found = rule(d, i)
        if found is not None:
            value, state, text = found
            out.append({"key": key, "label": label, "group": group, "value": value, "state": state,
                        "text": text, "why": why, "scored": True})
    return out


def score_of(gauges: list[dict[str, Any]]) -> int:
    return sum((g["state"] == "tailwind") - (g["state"] == "headwind") for g in gauges if g.get("scored"))


def verdict(score: int) -> str:
    return "tailwinds" if score >= SCORE_CUT else "headwinds" if score <= -SCORE_CUT else "mixed"


def basket_forward(d: Daily, days: int = LOOKAHEAD_DAYS) -> np.ndarray:
    """Average return of the alt-coins over the following ``days``, per day (NaN near the end)."""
    out = np.full(len(d.ts), np.nan)
    if len(d.ts) > days:
        with np.errstate(invalid="ignore", divide="ignore"):
            moves = d.alts[days:] / d.alts[:-days] - 1.0
        counted = np.isfinite(moves).sum(axis=1)
        out[:-days][counted >= 3] = np.nanmean(moves[counted >= 3], axis=1)
    return out


def evidence(d: Daily) -> dict[str, Any]:
    """What the alt-coins did in the week after each kind of backdrop, over the stored history."""
    forward = basket_forward(d)
    scores = np.full(len(d.ts), np.nan)
    for i in range(200, len(d.ts)):
        gauges = read(d, i)
        if len(gauges) >= 6:
            scores[i] = score_of(gauges)
    usable = np.isfinite(scores) & np.isfinite(forward)
    groups = []
    for name in ("tailwinds", "mixed", "headwinds"):
        pick = usable & np.array([np.isfinite(s) and verdict(int(s)) == name for s in scores])
        moves = forward[pick]
        groups.append({
            "name": name, "days": int(pick.sum()),
            "median": float(np.median(moves)) if len(moves) else None,
            "positive": float((moves > 0).mean()) if len(moves) else None,
        })
    by_name = {g["name"]: g for g in groups}
    best, worst = by_name["tailwinds"], by_name["headwinds"]
    separates = None
    if best["days"] >= MIN_GROUP_DAYS and worst["days"] >= MIN_GROUP_DAYS:
        separates = bool(best["median"] > worst["median"] and best["positive"] > worst["positive"])
    return {"groups": groups, "days": int(usable.sum()), "lookahead_days": LOOKAHEAD_DAYS,
            "independent_weeks": int(usable.sum() // LOOKAHEAD_DAYS), "separates": separates,
            "score_cut": SCORE_CUT}


def summary(d: Daily) -> dict[str, Any]:
    """Today's gauges, their score and verdict, the unscored context and the historical evidence."""
    gauges = read(d)
    context = []
    for key, label, text, why in d.context.get("notes", []):
        context.append({"key": key, "label": label, "group": "Risk and positioning", "state": None,
                        "text": text, "why": why, "scored": False})
    score = score_of(gauges)
    return {"as_of_ms": int(d.ts[-1]), "gauges": gauges, "context": context, "score": score,
            "verdict": verdict(score), "tailwinds": sum(g["state"] == "tailwind" for g in gauges),
            "headwinds": sum(g["state"] == "headwind" for g in gauges), "evidence": evidence(d)}
