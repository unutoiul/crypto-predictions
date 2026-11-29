"""Live read-out of saved models, with the Binance fetch replaced by the synthetic market."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare import backtest as bt
from crypto_compare import live, runs
from crypto_compare.config import load_config
from crypto_compare.ml_model import BinaryModel
from crypto_compare.preprocessing import build_features
from crypto_compare.utils import MS_PER_MINUTE, read_json

from conftest import TEST_OVERRIDES, fetcher, now_after


@pytest.fixture(scope="module")
def trained(store, tmp_path_factory):
    cfg = load_config(overrides={**TEST_OVERRIDES, "controls": []})
    root = tmp_path_factory.mktemp("live")
    bt.run_experiment(cfg, ["test"], run_id="live", out_root=root, store=store, write_report=False)
    return root


def test_signals_match_the_models_applied_by_hand(trained, frames):
    models_dir, run_id, regime = runs.latest_models_dir(root=trained)
    assert (run_id, regime) == ("live", "test")
    out = live.live_signals(models_dir, fetch=fetcher(frames), now_ms=now_after(frames))
    assert out["leader"] == "BTC" and len(out["signals"]) == 3
    assert out["as_of_ms"] == int(frames["BTC"]["open_time"][-1]) + MS_PER_MINUTE
    assert out["leader_price"] == pytest.approx(frames["BTC"]["close"][-1])

    payload = read_json(models_dir / "LAGA.json")
    btc = np.append(frames["BTC"]["close"].to_numpy()[-10:], frames["BTC"]["close"][-1])
    alt = np.append(frames["LAGA"]["close"].to_numpy()[-10:], frames["LAGA"]["close"][-1])
    row = build_features(btc, alt)[0][-1:]
    expected = float(BinaryModel.from_dict(payload["entry"]).predict_proba(row)[0])
    laga = next(s for s in out["signals"] if s["symbol"] == "LAGA")
    assert laga["status"] == "ok" and laga["p_entry"] == pytest.approx(expected)
    assert laga["entry"] == (expected > 0.5)
    assert laga["action"] == ("enter" if laga["entry"] else "hold" if laga["hold"] else "stay_out")
    assert laga["alt_return"] == pytest.approx(np.log(alt[-2] / alt[-3]))
    assert laga["entry_threshold"] == payload["entry_threshold"]


def test_the_bar_still_in_progress_is_ignored(trained, frames):
    models_dir, _, _ = runs.latest_models_dir(root=trained)
    now = now_after(frames)
    closed = live.live_signals(models_dir, fetch=fetcher(frames), now_ms=now)
    with_open_bar = live.live_signals(models_dir, fetch=fetcher(frames, in_progress=True), now_ms=now)
    assert with_open_bar["as_of_ms"] == closed["as_of_ms"]
    for a, b in zip(closed["signals"], with_open_bar["signals"]):
        assert a["p_entry"] == pytest.approx(b["p_entry"]) and a["price"] == b["price"]


def test_coins_without_recent_bars_are_left_out_and_stale_ones_flagged(trained, frames):
    models_dir, _, _ = runs.latest_models_dir(root=trained)
    out = live.live_signals(models_dir, fetch=fetcher(frames, missing={"SYNC"}, drop_last_for={"LAGB"}),
                            now_ms=now_after(frames))
    status = {s["symbol"]: s["status"] for s in out["signals"]}
    assert status == {"LAGA": "ok", "LAGB": "stale"}     # SYNC has no bars on Binance, so it is not listed at all
    assert "error" not in out


def test_missing_leader_or_failing_fetch_gives_an_error_message(trained, frames, tmp_path):
    models_dir, _, _ = runs.latest_models_dir(root=trained)
    out = live.live_signals(models_dir, fetch=fetcher(frames, missing={"BTC"}), now_ms=now_after(frames))
    assert out["signals"] == [] and "no recent BTC data" in out["error"]

    def broken(pair, limit):
        raise ConnectionError("network down")

    assert "error" in live.live_signals(models_dir, fetch=broken, now_ms=now_after(frames))
    assert live.live_signals(tmp_path, fetch=broken)["signals"] == []


def test_run_helpers(trained):
    assert runs.valid_run_id("20261129-031500-bull") and not runs.valid_run_id("../x") and not runs.valid_run_id("")
    assert not runs.valid_run_id("a/b") and not runs.valid_run_id("..")
    listing = runs.list_runs(trained)
    assert [r["run_id"] for r in listing] == ["live"] and listing[0]["regimes"][0]["has_models"]
    assert len(runs.list_models(trained)) == 3
    assert runs.latest_models_dir("nope", root=trained) is None
    assert runs.latest_models_dir(regime="nope", root=trained) is None
    assert runs.load_run("live", trained)["run_id"] == "live" and runs.load_run("nope", trained) is None
    assert runs.delete_run("nope", trained) is False
    assert runs.delete_run("live", trained) is True and runs.list_runs(trained) == []
