"""Shared fixtures: a synthetic market with a planted lead-lag relationship.

Nothing here touches the network. The synthetic symbols are

    BTC    the leader (random walk)
    LAGA   follows BTC one minute later (strong lag)       -> the strategy should work
    LAGB   follows BTC one minute later, 10% of its minutes print no trade
    SYNC   moves with BTC in the same minute (no lag)      -> nothing to exploit

so every test has a known ground truth.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import yaml

os.environ.setdefault("BINANCE_API_BASE", "https://api.binance.com/api/v3")

from crypto_compare import data_loader as dl  # noqa: E402
from crypto_compare.config import load_config  # noqa: E402
from crypto_compare.utils import MS_PER_MINUTE, date_to_ms  # noqa: E402

START = "2024-01-01"
END = "2024-01-06"
N_BARS = 6 * 1440
SYMBOLS = ["BTC", "LAGA", "LAGB", "SYNC"]

TEST_OVERRIDES = {
    "universe": {"small_caps": ["LAGA", "LAGB"], "references": ["SYNC"]},
    "regimes": {"test": {"label": "Synthetic test regime", "start": START, "end": END}},
    "split": {"oos_days": 2, "embargo_minutes": 5},
    "model": {"params": {"n_estimators": 20}, "workers": 2, "num_threads": 1},
    "controls": ["shuffled_btc", "random_labels"],
    "validation": {"pbo_blocks": 6},
    "walk_forward": {"train_days": 2, "test_days": 1, "step_days": 1},
}


def make_frames(n: int = N_BARS, seed: int = 7) -> dict[str, pl.DataFrame]:
    """Synthetic 1-minute klines for the four test symbols."""
    rng = np.random.default_rng(seed)
    r_btc = rng.normal(0.0, 0.0008, n)
    lagged = np.concatenate([[0.0], r_btc[:-1]])
    returns = {
        "BTC": r_btc,
        "LAGA": 0.6 * lagged + rng.normal(0.0, 0.0003, n),
        "LAGB": 0.5 * lagged + rng.normal(0.0, 0.0003, n),
        "SYNC": 0.8 * r_btc + rng.normal(0.0, 0.0003, n),
    }
    quiet = rng.random(n) < 0.10  # LAGB: minutes without a trade
    quiet[0] = False
    returns["LAGB"] = np.where(quiet, 0.0, returns["LAGB"])
    ts = date_to_ms(START) + np.arange(n, dtype=np.int64) * MS_PER_MINUTE

    frames = {}
    for i, sym in enumerate(SYMBOLS):
        close = (100.0 * (i + 1)) * np.exp(np.cumsum(returns[sym]))
        open_ = np.concatenate([[100.0 * (i + 1)], close[:-1]])
        wiggle = np.abs(rng.normal(0.0, 0.0002, n))
        high = np.maximum(open_, close) * (1 + wiggle)
        low = np.minimum(open_, close) * (1 - wiggle)
        trades = rng.poisson(40, n).astype(np.int64) + 1
        volume = rng.uniform(50_000, 150_000, n)
        if sym == "LAGB":
            trades = np.where(quiet, 0, trades)
            volume = np.where(quiet, 0.0, volume)
            high = np.where(quiet, close, high)
            low = np.where(quiet, close, low)
        frames[sym] = pl.DataFrame({
            "open_time": ts, "open": open_, "high": high, "low": low, "close": close,
            "volume": volume / close, "quote_volume": volume, "trades": trades,
        })
    return frames


def write_store(store: Path, frames: dict[str, pl.DataFrame]) -> None:
    for sym, df in frames.items():
        pair = f"{sym}USDT"
        dl._write_month(store / pair, pair, "2024-01", [df])


def fetcher(frames, *, missing=(), drop_last_for=(), in_progress=False):
    """Fake Binance: the last ``limit`` synthetic bars; optionally one extra bar that has not closed yet."""
    def fetch(pair, limit):
        sym = pair[:-4]
        if sym in missing:
            return None
        rows = frames[sym].tail(limit).to_dicts()
        if sym in drop_last_for:
            rows = rows[:-1]
        out = [[r["open_time"], r["open"], r["high"], r["low"], r["close"], r["volume"],
                r["open_time"] + MS_PER_MINUTE - 1, r["quote_volume"], r["trades"], 0, 0, 0] for r in rows]
        if in_progress:
            last = out[-1]
            out.append([last[0] + MS_PER_MINUTE, last[4], last[4], last[4], last[4] * 2, 1.0,
                        last[0] + 2 * MS_PER_MINUTE - 1, 1.0, 1, 0, 0, 0])
        return out

    return fetch


def now_after(frames):
    return int(frames["BTC"]["open_time"][-1]) + MS_PER_MINUTE + 5_000   # five seconds into the next minute


@pytest.fixture(scope="session")
def frames() -> dict[str, pl.DataFrame]:
    return make_frames()


@pytest.fixture(scope="session")
def store(tmp_path_factory, frames) -> Path:
    root = tmp_path_factory.mktemp("store") / "binance_spot_1m"
    write_store(root, frames)
    return root


@pytest.fixture(scope="session")
def panel(store):
    return dl.load_panel(SYMBOLS, START, END, store=store)


@pytest.fixture()
def cfg() -> dict:
    return load_config(overrides=TEST_OVERRIDES)


@pytest.fixture(scope="session")
def config_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("cfg") / "test_config.yaml"
    path.write_text(yaml.safe_dump(TEST_OVERRIDES), encoding="utf-8")
    return path


@pytest.fixture()
def workspace(tmp_path, store, monkeypatch) -> Path:
    """Point the engine's data / report folders at a temp dir that already holds the synthetic store."""
    import shutil

    data_root = tmp_path / "data"
    shutil.copytree(store, data_root / "binance_spot_1m")
    monkeypatch.setenv("CC_DATA_DIR", str(data_root))
    monkeypatch.setenv("CC_REPORTS_DIR", str(tmp_path / "reports"))
    return tmp_path
