"""Before a study: what every impact threshold would give, followed down the chain.

Finding the impacts needs the leader's bars only, so this takes about a second where the study
takes half a minute. For every threshold a study accepts it counts the impacts of each
timeframe, and then asks of them what the next steps will ask:

* the study leaves out a timeframe whose bars do not cover the warm-up;
* training scores a test month only with a model that had ``MIN_TRAIN_CASES`` earlier cases,
  and stops when the scored cases of a timeframe stay below that number;
* a pattern has a tested edge only with trades on ``MIN_DAYS`` different days.

A case is one coin at one impact, so the cases are counted as impacts times coins. A coin that
was listed later has fewer: the study itself gives the exact numbers.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..utils import MS_PER_DAY, MS_PER_MINUTE, ms_to_iso
from .analysis import MIN_EVENT_BARS
from .bars import load_market
from .events import WARMUP, entry_delay_seconds, impact_scores, spread_of, typical_move
from .training import MIN_TRAIN_CASES, fold_windows, outcome_wait_ms, test_plan

GRID = [k / 10 for k in range(10, 101)]     # 1.0x to 10.0x in tenths: the thresholds a study accepts


def _reached(level: np.ndarray) -> np.ndarray:
    """How many entries reach each threshold of the grid; ``level`` is how many thresholds an entry reaches."""
    return np.bincount(level, minlength=len(GRID) + 1)[::-1].cumsum()[::-1][1:]


def impacts(settings: dict[str, Any], defaults: dict[str, Any], *, data_store: Path | None = None) -> dict[str, Any]:
    """Per timeframe and for every threshold of ``GRID``: the impacts, and what training goes on to score.

    ``settings`` are the cleaned settings of a study; the threshold in them plays no part.
    ``scored_cases`` are the cases of the test months that have a trained model, ``scored_days``
    the days those impacts fall on. Both lists run along ``grid``, like ``impacts``.
    """
    leader, coins = settings["leader"], len(settings["coins"])
    market = load_market([leader], settings["start"], settings["end"], settings["timeframes"], store=data_store)
    plan = test_plan(market.start_ms, market.end_ms, defaults)       # weeks instead of months for a short history
    windows = fold_windows(market.start_ms, market.end_ms, min_train_days=plan["min_train_days"],
                           test_days=plan["test_days"])
    grid = np.asarray(GRID)
    timeframes: dict[str, dict[str, Any]] = {}
    for tf in settings["timeframes"]:
        bars = market.bars[tf]
        move, score = impact_scores(bars, leader)
        size = np.abs(score)
        size[:WARMUP] = np.nan
        seen = np.isfinite(size)
        if bars.n_bars < WARMUP + MIN_EVENT_BARS or not seen.any():
            timeframes[tf] = {"too_short": True, "bars": bars.n_bars, "bars_needed": WARMUP + MIN_EVENT_BARS}
            continue
        closed = bars.ts[seen] + bars.step_ms                        # when a bar is known, as for the cases
        level = np.searchsorted(grid, size[seen], side="right")
        # the largest move of every day: a day counts for a threshold when one of its bars reaches it
        day = closed // MS_PER_DAY
        first = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
        day_level, day_start = np.maximum.reduceat(level, first), closed[first]

        wait = outcome_wait_ms(tf, entry_delay_seconds(settings))
        scored = np.zeros(len(grid), dtype=np.int64)
        days = np.zeros(len(grid), dtype=np.int64)
        for lo, hi in windows:
            known = np.searchsorted(closed, lo - wait, side="right")         # outcome known before the month begins
            trained = coins * _reached(level[:known]) >= MIN_TRAIN_CASES
            a, b = np.searchsorted(closed, [lo, hi], side="left")
            scored += np.where(trained, _reached(level[a:b]), 0)
            a, b = np.searchsorted(day_start, [lo, hi], side="left")
            days += np.where(trained, _reached(day_level[a:b]), 0)

        usable = bars.n_bars - WARMUP
        timeframes[tf] = {
            "bars": int(usable), "days": usable * bars.step_ms / MS_PER_DAY,
            "typical_move": float(np.nanmedian(typical_move(pd.DataFrame(move), spread=spread_of(tf))[0].to_numpy())),
            "impacts": _reached(level).tolist(),
            "scored_cases": (coins * scored).tolist(), "scored_days": days.tolist(),
        }
    return {
        "leader": leader, "coins": coins, "start": settings["start"],
        "end": ms_to_iso(market.end_ms - MS_PER_MINUTE)[:10], "grid": GRID,
        "min_train_days": plan["min_train_days"], "test_days": plan["test_days"], "test_months": len(windows),
        "rules": {"min_train_cases": MIN_TRAIN_CASES, "min_days": plan["min_days"]},
        "timeframes": timeframes,
    }
