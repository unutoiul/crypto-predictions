"""Scheduled events: what is coming, and how far prices moved around the same kind of event before.

Nobody can forecast whether an inflation print or a rate decision lands above or below what the
market expects. What can be measured is how the market behaved around the last ones: how much
larger the move was than in an ordinary hour, and whether it leaned one way. That is the
``study`` here. It predicts the size of the move, and it says honestly when the direction was
a coin flip.

Nothing here touches the network.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import yaml
from scipy.stats import binomtest

from ..utils import config_dir, parse_date
from .bars import HOUR_MS, HourPanel
from .forecast import LEADERS

DAY_MS = 86_400_000
EASTERN = ZoneInfo("America/New_York")
WINDOWS = (1, 4, 24)            # hours measured from the start of the event hour
MIN_EVENTS = 6                  # fewer past events than this and no study is shown
LEAN_P = 0.01                   # a direction counts as a lean only if chance would give it 1 time in 100
EXPIRY = {"kind": "expiry", "label": "Monthly options expiry"}
FEED_KINDS = (("fomc", ("FOMC", "Federal Funds Rate")), ("cpi", ("CPI",)), ("jobs", ("Non-Farm", "Nonfarm")))


def load_calendar(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """``{kind: {label, times_ms}}`` from ``config/events.yaml``, release times converted to UTC."""
    with open(path or config_dir() / "events.yaml", "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    out = {}
    for kind, entry in (raw.get("kinds") or {}).items():
        hour, minute = (int(part) for part in str(entry.get("time", "08:30")).split(":"))
        times = []
        for value in entry.get("dates") or []:
            day = parse_date(value)
            local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=EASTERN)
            times.append(int(local.astimezone(timezone.utc).timestamp() * 1000))
        out[kind] = {"label": entry.get("label", kind), "times_ms": sorted(times)}
    return out


def options_expiries(start_ms: int, end_ms: int) -> list[int]:
    """The last Friday of every month at 08:00 UTC, when the monthly crypto options settle."""
    out = []
    cursor = datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc).replace(day=1, hour=8, minute=0, second=0, microsecond=0)
    end = datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc)
    while cursor <= end + timedelta(days=31):
        first_of_next = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        last_day = first_of_next - timedelta(days=1)
        friday = last_day - timedelta(days=(last_day.weekday() - 4) % 7)
        stamp = int(friday.timestamp() * 1000)
        if start_ms <= stamp <= end_ms:
            out.append(stamp)
        cursor = first_of_next
    return out


def all_kinds(calendar: dict[str, dict[str, Any]], start_ms: int, end_ms: int) -> dict[str, dict[str, Any]]:
    """The configured releases plus the computed options expiries, limited to [start_ms, end_ms]."""
    kinds = {kind: {"label": entry["label"], "times_ms": [t for t in entry["times_ms"] if start_ms <= t <= end_ms]}
             for kind, entry in calendar.items()}
    kinds[EXPIRY["kind"]] = {"label": EXPIRY["label"], "times_ms": options_expiries(start_ms, end_ms)}
    return kinds


# --------------------------------------------------------------------------- what happened before
def _moves(panel: HourPanel, rows: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Log move of Bitcoin and of the average alt-coin from the open of each row over ``window`` hours."""
    rows = rows[(rows >= 0) & (rows + window - 1 < panel.n_hours)]
    lead = panel.symbols.index(LEADERS[0])
    others = [j for j, s in enumerate(panel.symbols) if s not in LEADERS]
    with np.errstate(invalid="ignore", divide="ignore"):
        move = np.log(panel.close[rows + window - 1] / panel.open[rows])
    counted = np.isfinite(move[:, others]).sum(axis=1)
    basket = np.full(len(rows), np.nan)
    basket[counted > 0] = np.nanmean(move[counted > 0][:, others], axis=1)
    return move[:, lead], basket


def _describe(event: np.ndarray, usual: np.ndarray) -> dict[str, Any] | None:
    event, usual = event[np.isfinite(event)], usual[np.isfinite(usual)]
    if len(event) < MIN_EVENTS or len(usual) < 30:
        return None
    typical, normal = float(np.median(np.abs(event))), float(np.median(np.abs(usual)))
    ups, usual_up = int((event > 0).sum()), float((usual > 0).mean())
    # did the direction lean, beyond what this few events can show by chance?
    chance = float(binomtest(ups, len(event), min(max(usual_up, 0.01), 0.99)).pvalue)
    return {
        "events": int(len(event)), "typical_move": float(np.expm1(typical)), "normal_move": float(np.expm1(normal)),
        "times_normal": typical / normal if normal > 0 else None,
        "ups": ups, "up_share": ups / len(event), "up_share_normal": usual_up,
        "lean": None if chance >= LEAN_P else ("up" if ups / len(event) > usual_up else "down"),
        "median_move": float(np.expm1(np.median(event))),
    }


def study(panel: HourPanel, times_ms: list[int]) -> dict[str, Any] | None:
    """Moves in the hour of the event and the 4 and 24 hours from it, against ordinary hours at the same time of day."""
    rows = np.array([(t - int(panel.ts[0])) // HOUR_MS for t in times_ms
                     if panel.ts[0] <= t < panel.ts[-1] + HOUR_MS], dtype=np.int64)
    if len(rows) < MIN_EVENTS:
        return None
    hours = np.unique((panel.ts[rows] // HOUR_MS) % 24)
    same_hour = np.nonzero(np.isin((panel.ts // HOUR_MS) % 24, hours))[0]
    ordinary = np.setdiff1d(same_hour, rows)
    out: dict[str, Any] = {"events": int(len(rows)), "first_ms": int(panel.ts[rows.min()]), "windows": {}}
    for window in WINDOWS:
        btc_event, alt_event = _moves(panel, rows, window)
        btc_usual, alt_usual = _moves(panel, ordinary, window)
        btc, alts = _describe(btc_event, btc_usual), _describe(alt_event, alt_usual)
        if btc and alts:
            out["windows"][str(window)] = {"btc": btc, "alts": alts}
    return out if out["windows"] else None


# --------------------------------------------------------------------------- what is coming
def _feed_kind(title: str) -> str | None:
    for kind, words in FEED_KINDS:
        if any(word.lower() in title.lower() for word in words):
            return kind
    return None


def upcoming(calendar: dict[str, dict[str, Any]], now_ms: int, *, days: int = 45,
             feed: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Events from now to ``days`` ahead, soonest first.

    ``feed`` is this week's public calendar: its high-impact US releases are added, except
    those the configured calendar already lists and the separate lines of such a release.
    """
    horizon = now_ms + days * DAY_MS
    out = [{"kind": kind, "label": entry["label"], "time_ms": t, "source": "calendar"}
           for kind, entry in all_kinds(calendar, now_ms, horizon).items() for t in entry["times_ms"]]
    for row in feed or []:
        if row.get("country") != "USD" or row.get("impact") != "High" or not now_ms <= row["time_ms"] <= horizon:
            continue
        kind = _feed_kind(row["title"])
        if kind and any(e["kind"] == kind and abs(e["time_ms"] - row["time_ms"]) < 12 * HOUR_MS for e in out):
            continue
        # a line of a release the calendar already lists (the unemployment rate inside the jobs report)
        if any(e["source"] == "calendar" and abs(e["time_ms"] - row["time_ms"]) < HOUR_MS // 2 for e in out):
            continue
        out.append({"kind": kind or "other", "label": row["title"], "time_ms": row["time_ms"], "source": "feed",
                    "forecast": row.get("forecast"), "previous": row.get("previous")})
    return sorted(out, key=lambda e: e["time_ms"])


def outdated(calendar: dict[str, dict[str, Any]], now_ms: int) -> list[str]:
    """Labels of the configured releases that have no date ahead: the calendar file needs new dates."""
    return [entry["label"] for entry in calendar.values() if not any(t > now_ms for t in entry["times_ms"])]


def summary(panel: HourPanel, calendar: dict[str, dict[str, Any]], now_ms: int,
            feed: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Upcoming events with the study of their kind, plus the studies themselves."""
    kinds = all_kinds(calendar, int(panel.ts[0]), int(panel.ts[-1]))
    studies = {}
    for kind, entry in kinds.items():
        found = study(panel, entry["times_ms"])
        if found:
            studies[kind] = {"label": entry["label"], **found}
    ahead = upcoming(calendar, now_ms, feed=feed)
    return {"now_ms": now_ms, "upcoming": ahead, "studies": studies, "outdated": outdated(calendar, now_ms),
            "next_ms": ahead[0]["time_ms"] if ahead else None}
