"""End-to-end backtests on the synthetic market, where the right answer is known."""
from __future__ import annotations

import csv
import json

import numpy as np
import polars as pl
import pytest

from crypto_compare import backtest as bt
from crypto_compare import data_loader as dl
from crypto_compare.config import custom_regime, deep_merge, get_regime, load_config
from crypto_compare.utils import MS_PER_DAY, MS_PER_MINUTE, date_to_ms

from conftest import END, START, SYMBOLS, TEST_OVERRIDES, make_frames, write_store


def strict_json(path):
    def reject(token):
        raise AssertionError(f"non-standard JSON token {token}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


@pytest.fixture(scope="module")
def experiment(store, tmp_path_factory):
    """One full run shared by the tests below (controls include one that must be skipped)."""
    cfg = load_config(overrides={**TEST_OVERRIDES, "controls": ["shuffled_btc", "random_labels", "eth_leader"]})
    out_root = tmp_path_factory.mktemp("reports")
    logs: list[str] = []
    progress: list[float] = []
    results = bt.run_experiment(cfg, ["test"], run_id="exp", out_root=out_root, store=store, log=logs.append,
                                progress=lambda f, phase, detail: progress.append(f))
    return {"cfg": cfg, "results": results, "dir": out_root / "exp", "logs": logs, "progress": progress,
            "out_root": out_root}


# ----------------------------------------------------------------------------- fold masks
def test_masks_split_in_sample_and_out_of_sample_with_an_embargo(panel, cfg):
    oos_start = date_to_ms("2024-01-05")
    masks = bt.build_masks(panel.ts, date_to_ms(START), oos_start, date_to_ms(END) + MS_PER_DAY, cfg)
    assert masks.embargo == 5
    assert masks.is_mask.sum() == 4 * 1440 - 5 and masks.oos_mask.sum() == 2 * 1440
    assert not (masks.is_mask & masks.oos_mask).any()
    assert panel.ts[masks.is_mask].max() == oos_start - 6 * MS_PER_MINUTE
    assert panel.ts[masks.oos_mask].min() == oos_start
    np.testing.assert_array_equal(masks.fit_mask, masks.is_mask)
    np.testing.assert_array_equal(masks.select_mask, masks.is_mask)
    described = masks.describe(panel.ts)
    assert described["out_of_sample"]["start"] == "2024-01-05 00:00" and described["in_sample"]["bars"] == 5755


def test_validation_mode_selects_on_bars_the_models_never_saw(panel):
    cfg = load_config(overrides={**TEST_OVERRIDES, "selection": {"mode": "validation", "validation_fraction": 0.25}})
    masks = bt.build_masks(panel.ts, date_to_ms(START), date_to_ms("2024-01-05"), date_to_ms(END) + MS_PER_DAY, cfg)
    assert not (masks.fit_mask & masks.select_mask).any()
    assert (masks.fit_mask | masks.select_mask)[~masks.is_mask].sum() == 0
    assert panel.ts[masks.fit_mask].max() < panel.ts[masks.select_mask].min() - 5 * MS_PER_MINUTE
    assert masks.select_mask.sum() == pytest.approx(0.25 * masks.is_mask.sum(), abs=2)


def test_too_short_a_window_is_rejected(panel, cfg):
    with pytest.raises(dl.DataError, match="not enough bars"):
        bt.build_masks(panel.ts, date_to_ms(START), date_to_ms(START) + 100 * MS_PER_MINUTE,
                       date_to_ms(START) + 150 * MS_PER_MINUTE, cfg)


def test_extended_features_widen_the_embargo(panel):
    cfg = load_config(overrides={**TEST_OVERRIDES, "model": {"feature_set": "extended"}})
    masks = bt.build_masks(panel.ts, date_to_ms(START), date_to_ms("2024-01-05"), date_to_ms(END) + MS_PER_DAY, cfg)
    assert masks.embargo == 16


# ----------------------------------------------------------------------------- the full experiment
def test_run_writes_every_output_file(experiment):
    run_dir = experiment["dir"]
    for name in ("results.json", "report.html", "performance.csv", "grid_search.csv", "execution.csv",
                 "exits.csv", "controls.csv"):
        assert (run_dir / name).exists(), name
    assert sorted(p.name for p in (run_dir / "models" / "test").glob("*.json")) == ["LAGA.json", "LAGB.json", "SYNC.json"]
    stored = strict_json(run_dir / "results.json")                  # valid JSON: no NaN / Infinity
    assert stored["run_id"] == "exp" and stored["mode"] == "regimes" and "test" in stored["regimes"]
    assert stored["files"]["report"] == "report.html"
    assert experiment["progress"][-1] == pytest.approx(1.0) and max(experiment["progress"]) <= 1.0 + 1e-9
    assert any("thresholds" in line for line in experiment["logs"])


def test_the_planted_lag_is_found_and_the_synchronous_coin_is_not(experiment):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    coins = base["coins"]
    assert set(coins) == {"LAGA", "LAGB", "SYNC"}
    for sym in ("LAGA", "LAGB"):
        assert coins[sym]["group"] == "small_cap"
        assert coins[sym]["lag"]["total_return"] > 0.1 > abs(coins[sym]["bh"]["total_return"])
        assert coins[sym]["model"]["entry"]["auc"] > 0.7
        assert coins[sym]["lag"]["hit_rate"] > 0.5 and coins[sym]["lag"]["n_trades"] > 100
    assert coins["SYNC"]["group"] == "reference"
    assert coins["SYNC"]["model"]["entry"]["auc"] < 0.56              # nothing to predict
    assert coins["SYNC"]["lag"]["total_return"] < 0.1 * coins["LAGA"]["lag"]["total_return"]
    assert base["mean_oos_return"] == pytest.approx(
        np.mean([coins["LAGA"]["lag"]["total_return"], coins["LAGB"]["lag"]["total_return"]]))
    assert base["features"] == ["leader_ret_1", "alt_ret_1"] and base["leader"] == "BTC"
    assert coins["LAGB"]["oos_zero_trade_pct"] > 5


def test_threshold_grid_and_selection(experiment):
    cfg = experiment["cfg"]
    base = experiment["results"]["regimes"]["test"]["baseline"]
    assert len(base["grid"]) == len(cfg["grid"]["entry"]) * len(cfg["grid"]["hold"]) == len(base["oos_grid"])
    top = max(base["grid"], key=lambda r: r["mean_return"])
    assert (base["best"]["entry"], base["best"]["hold"]) == (top["entry"], top["hold"])
    assert base["best"]["mean_return"] == top["mean_return"] == base["mean_is_return"]
    assert set(top["returns"]) == {"LAGA", "LAGB"}                    # thresholds are tuned on the small caps only
    assert 1 <= base["oos_rank_of_selected"] <= 16


def test_overfitting_statistics_recognise_a_real_signal(experiment):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    assert base["dsr"]["dsr"] > 0.95 and base["dsr"]["n_trials"] == 16
    assert base["pbo"]["pbo"] < 0.5 and base["pbo"]["n_configs"] == 16 and base["pbo"]["n_blocks"] == 6


def test_controls_remove_the_edge(experiment):
    res = experiment["results"]["regimes"]["test"]
    baseline = res["baseline"]["mean_oos_return"]
    assert res["controls"]["shuffled_btc"]["mean_oos_return"] < 0.2 * baseline
    assert res["controls"]["random_labels"]["mean_oos_return"] < 0.2 * baseline
    assert "skipped" in res["controls"]["eth_leader"]                 # no ETH in the synthetic market
    assert res["controls"]["shuffled_btc"]["features"] == ["leader_ret_1", "alt_ret_1"]


def test_execution_scenarios(experiment):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    scen = {s["name"]: s for s in base["execution"]}
    paper = base["coins"]["LAGA"]["lag"]["total_return"]
    assert scen["paper_close"]["same_thresholds"]["returns"]["LAGA"] == pytest.approx(paper, rel=1e-12)
    # In this market every bar opens at the previous close and LAGA trades every minute,
    # so "fill at the next open" must be exactly the paper's assumption.
    assert scen["next_open"]["same_thresholds"]["returns"]["LAGA"] == pytest.approx(paper, rel=1e-9)
    # LAGB has silent minutes in which nothing can fill.
    assert scen["next_open"]["same_thresholds"]["returns"]["LAGB"] != pytest.approx(
        base["coins"]["LAGB"]["lag"]["total_return"], rel=1e-6)
    assert scen["next_open_spread"]["same_thresholds"]["returns"]["LAGA"] <= scen["next_open"]["same_thresholds"]["returns"]["LAGA"] + 1e-12
    # The planted lag lasts one minute: acting one bar late misses it.
    assert scen["next_open_spread_delay"]["same_thresholds"]["returns"]["LAGA"] < 0.2 * paper
    assert scen["next_open_spread_delay"]["reoptimized"]["mean_return"] < 0.2 * base["mean_oos_return"]
    for s in scen.values():
        assert set(s["reoptimized"]) >= {"entry", "hold", "mean_return", "returns", "trades"}
        assert all(v >= 0 for v in s["half_spread_bps"].values())


def test_exit_rules(experiment):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    exits = {e["name"]: e for e in base["exits"]}
    assert set(exits) == {e["name"] for e in experiment["cfg"]["exits"]}
    assert exits["model_hold"]["paper"]["mean_return"] == pytest.approx(base["mean_oos_return"], rel=1e-12)
    # a one-minute hold is the natural exit for a one-minute lag
    assert exits["time_1m"]["paper"]["mean_return"] > 0.03
    assert exits["time_1m"]["paper"]["avg_duration_bars"] == pytest.approx(1.0)
    assert exits["time_15m"]["paper"]["avg_duration_bars"] == pytest.approx(15.0, abs=0.5)
    assert exits["time_15m"]["paper"]["mean_trades"] < exits["time_1m"]["paper"]["mean_trades"]
    assert base["realistic_scenario"] == "next_open_spread" and "realistic" in exits["tp_sl_fixed"]


def test_equity_curves_end_at_the_reported_returns(experiment):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    eq = base["equity"]
    assert len(eq["ts"]) <= 300 and eq["ts"] == sorted(eq["ts"])
    for sym, coin in base["coins"].items():
        assert eq["series"][sym]["lag"][-1] == pytest.approx(coin["lag"]["total_return"] * 100, abs=0.01)
        assert eq["series"][sym]["bh"][-1] == pytest.approx(coin["bh"]["total_return"] * 100, abs=0.01)
    assert eq["portfolio"]["lag"][-1] == pytest.approx(base["portfolio"]["lag"]["total_return"] * 100, abs=0.01)
    # ... and the portfolio is the headline number: the mean of the small caps' returns (Eq. 11)
    assert base["portfolio"]["lag"]["total_return"] == pytest.approx(base["mean_oos_return"])
    assert base["portfolio"]["bh"]["total_return"] == pytest.approx(base["mean_bh_return"])


def test_the_realistic_curve_is_the_account_behind_the_realistic_headline(experiment):
    res = experiment["results"]["regimes"]["test"]
    base, eq = res["baseline"], res["baseline"]["equity"]
    realistic = next(s for s in base["execution"] if s["name"] == base["realistic_scenario"])["reoptimized"]
    assert len(eq["portfolio"]["realistic"]) == len(eq["ts"])
    assert eq["portfolio"]["realistic"][-1] == pytest.approx(realistic["mean_return"] * 100, abs=0.01)
    assert eq["portfolio"]["realistic"][-1] == pytest.approx(res["assessment"]["realistic_return"] * 100, abs=0.01)
    for sym in base["coins"]:
        assert eq["series"][sym]["realistic"][-1] == pytest.approx(realistic["returns"][sym] * 100, abs=0.01)


def test_model_diagnostics_describe_what_the_classifiers_learned(experiment):
    res = experiment["results"]["regimes"]["test"]
    entry = res["baseline"]["coins"]["LAGA"]["model"]["entry"]
    # the planted lag sits in BTC's previous return, so that input carries the model
    assert set(entry["importance"]) == {"leader_ret_1", "alt_ret_1"}
    assert sum(entry["importance"].values()) == pytest.approx(1.0)
    assert entry["importance"]["leader_ret_1"] > 0.8
    cal = entry["calibration"]
    assert len(cal["edges"]) == 21 and len(cal["count"]) == len(cal["positive_rate"]) == 20
    assert sum(cal["count"]) == entry["n"]
    hits = sum(n * rate for n, rate in zip(cal["count"], cal["positive_rate"]) if n)
    assert hits == pytest.approx(entry["base_rate"] * entry["n"])
    # a model that has learned something is right more often where it is more confident
    filled = [rate for n, rate in zip(cal["count"], cal["positive_rate"]) if n]
    assert filled[-1] > 0.7 > 0.3 > filled[0]
    # controls keep the scores that are compared with the baseline, without the detail
    control = res["controls"]["random_labels"]["model"]["LAGA"]["entry"]
    assert set(control) == {"n", "accuracy", "precision", "base_rate", "predicted_rate", "auc"}
    assert abs(control["auc"] - 0.5) < 0.1 < entry["auc"] - 0.5      # random labels teach nothing


def test_assessment_and_paper_reference(experiment):
    res = experiment["results"]["regimes"]["test"]
    assert res["assessment"]["status"] in ("survives", "paper_only")
    assert res["assessment"]["paper_return"] == res["baseline"]["mean_oos_return"]
    assert len(res["assessment"]["points"]) >= 4
    assert res["paper"] == {"thresholds": None, "returns_pct": None}
    assert res["split"]["out_of_sample"]["bars"] == 2880 and res["regime"]["oos_start"] == "2024-01-05"


def test_report_and_csv_content(experiment):
    run_dir = experiment["dir"]
    page = (run_dir / "report.html").read_text(encoding="utf-8")
    assert "Synthetic test regime" in page and "<svg" in page and 'class="heatmap"' in page
    assert "nan" not in page.lower().replace("financial", "") and "None" not in page
    with open(run_dir / "performance.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["coin"] for r in rows] == ["LAGA", "LAGB", "SYNC"]
    assert float(rows[0]["lag_return"]) == pytest.approx(
        experiment["results"]["regimes"]["test"]["baseline"]["coins"]["LAGA"]["lag"]["total_return"])
    with open(run_dir / "grid_search.csv", newline="", encoding="utf-8") as fh:
        grid = list(csv.DictReader(fh))
    assert len(grid) == 16 and sum(r["selected"] == "True" for r in grid) == 1
    with open(run_dir / "controls.csv", newline="", encoding="utf-8") as fh:
        assert [r["variant"] for r in csv.DictReader(fh)] == ["baseline", "shuffled_btc", "random_labels"]


def test_saved_models_reproduce_the_signals(experiment, panel):
    from crypto_compare.ml_model import BinaryModel
    from crypto_compare.preprocessing import build_features

    payload = json.loads((experiment["dir"] / "models" / "test" / "LAGA.json").read_text(encoding="utf-8"))
    best = experiment["results"]["regimes"]["test"]["baseline"]["best"]
    assert (payload["entry_threshold"], payload["hold_threshold"]) == (best["entry"], best["hold"])
    assert payload["leader"] == "BTC" and payload["features"] == ["leader_ret_1", "alt_ret_1"]
    model = BinaryModel.from_dict(payload["entry"])
    X, _ = build_features(panel.get("close", "BTC"), panel.get("close", "LAGA"))
    proba = model.predict_proba(X[-500:])
    assert 0.05 < (proba > 0.5).mean() < 0.95


# ----------------------------------------------------------------------------- properties
def test_runs_are_deterministic(experiment, store):
    again = bt.run_experiment(experiment["cfg"], ["test"], run_id="again", out_root=experiment["out_root"],
                              store=store, write_report=False)
    a = experiment["results"]["regimes"]["test"]
    b = again["regimes"]["test"]
    assert a["baseline"]["best"] == b["baseline"]["best"]
    assert a["baseline"]["oos_returns"] == b["baseline"]["oos_returns"]
    assert a["baseline"]["grid"] == b["baseline"]["grid"]
    assert a["controls"]["random_labels"]["mean_oos_return"] == b["controls"]["random_labels"]["mean_oos_return"]
    assert a["controls"]["shuffled_btc"]["mean_oos_return"] == b["controls"]["shuffled_btc"]["mean_oos_return"]


def test_an_interrupted_run_resumes_from_its_checkpoints(experiment, store, monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError("everything should come from the checkpoints")

    monkeypatch.setattr(bt, "run_variant", must_not_run)
    resumed = bt.run_experiment(experiment["cfg"], ["test"], run_id="exp", out_root=experiment["out_root"],
                                store=store, write_report=False)
    assert resumed["regimes"]["test"]["baseline"]["best"] == experiment["results"]["regimes"]["test"]["baseline"]["best"]
    assert set(resumed["regimes"]["test"]["controls"]) == {"shuffled_btc", "random_labels", "eth_leader"}


def test_out_of_sample_data_cannot_influence_the_selection(tmp_path, frames, cfg):
    """Replace everything after the split with different prices: the in-sample side must not move."""
    cfg["controls"] = []
    regime = get_regime(cfg, "test")
    original_store = tmp_path / "a"
    write_store(original_store, frames)
    reference = bt.run_regime(cfg, regime, store=original_store)

    other = make_frames(seed=99)
    cut = date_to_ms("2024-01-05")
    changed = {}
    for sym in SYMBOLS:
        keep = frames[sym].filter(pl.col("open_time") < cut)
        tail = other[sym].filter(pl.col("open_time") >= cut)
        changed[sym] = pl.concat([keep, tail])
    changed_store = tmp_path / "b"
    write_store(changed_store, changed)
    altered = bt.run_regime(cfg, regime, store=changed_store)

    assert reference["baseline"]["grid"] == altered["baseline"]["grid"]
    assert reference["baseline"]["best"] == altered["baseline"]["best"]
    for sym in ("LAGA", "LAGB"):
        assert reference["baseline"]["coins"][sym]["is_lag_return"] == altered["baseline"]["coins"][sym]["is_lag_return"]
        assert reference["baseline"]["coins"][sym]["lag"]["total_return"] != altered["baseline"]["coins"][sym]["lag"]["total_return"]


def test_validation_selection_and_extended_features_run(store, tmp_path):
    cfg = load_config(overrides={**TEST_OVERRIDES, "controls": [],
                                 "selection": {"mode": "validation", "validation_fraction": 0.25},
                                 "model": {"feature_set": "extended"}})
    res = bt.run_regime(cfg, get_regime(cfg, "test"), store=store)
    base = res["baseline"]
    assert base["selection_mode"] == "validation" and len(base["features"]) == 12
    assert res["split"]["selection"]["bars"] < res["split"]["in_sample"]["bars"] / 3
    assert res["split"]["embargo_minutes"] == 16
    assert base["coins"]["LAGA"]["lag"]["total_return"] > 0.1


def test_simulate_single_matches_the_full_run(experiment, store):
    base = experiment["results"]["regimes"]["test"]["baseline"]
    cfg = experiment["cfg"]
    out = bt.simulate_single(cfg, get_regime(cfg, "test"), "LAGA", base["best"]["entry"], base["best"]["hold"],
                             store=store)
    assert out["out_of_sample"]["lag"]["total_return"] == pytest.approx(base["coins"]["LAGA"]["lag"]["total_return"])
    assert out["out_of_sample"]["bh"]["total_return"] == pytest.approx(base["coins"]["LAGA"]["bh"]["total_return"])
    assert out["in_sample"]["lag"]["n_trades"] > 0 and out["model"]["entry"]["auc"] > 0.7
    with pytest.raises(ValueError, match="execution"):
        bt.simulate_single(cfg, get_regime(cfg, "test"), "LAGA", 0.0, 0.0, "warp-speed", store=store)


def test_walk_forward(store, tmp_path, cfg):
    cfg["controls"] = []
    out = bt.run_walk_forward(cfg, START, END, run_id="wf", out_root=tmp_path, store=store)
    wf = out["walk_forward"]
    assert out["mode"] == "walk_forward" and len(wf["folds"]) == 4
    assert [f["oos_start"] for f in wf["folds"]] == ["2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]
    assert wf["coins"]["LAGA"]["lag"]["bars"] == 4 * 1440
    assert wf["mean_oos_return"] > 0.3 and wf["positive_folds"] == 4
    assert wf["dsr"]["n_trials"] == 17 and wf["dsr"]["dsr"] > 0.95
    # the realistic-fill track is evaluated fold by fold and stitched as well
    assert wf["realistic_scenario"] == "next_open_spread" and wf["mean_realistic_return"] is not None
    assert all(f["realistic"]["scenario"] == "next_open_spread" for f in wf["folds"])
    assert wf["coins"]["LAGA"]["realistic"]["bars"] == 4 * 1440
    assert len(wf["equity"]["portfolio"]["realistic"]) == len(wf["equity"]["ts"])
    # the stitched portfolio curve ends at the headline numbers
    assert wf["portfolio"]["lag"]["total_return"] == pytest.approx(wf["mean_oos_return"])
    assert wf["equity"]["portfolio"]["lag"][-1] == pytest.approx(wf["mean_oos_return"] * 100, abs=0.01)
    assert wf["equity"]["portfolio"]["realistic"][-1] == pytest.approx(wf["mean_realistic_return"] * 100, abs=0.01)
    assert wf["assessment"]["status"] in ("survives", "paper_only") and len(wf["assessment"]["points"]) >= 3
    assert wf["positive_folds_realistic"] <= 4
    # every fold keeps the scores of the models it trained
    assert all(set(f["model"]) == {"LAGA", "LAGB"} and f["model"]["LAGA"]["entry"]["auc"] > 0.7 for f in wf["folds"])
    assert (tmp_path / "wf" / "report.html").exists() and (tmp_path / "wf" / "folds.csv").exists()
    assert "Walk-forward" in (tmp_path / "wf" / "report.html").read_text(encoding="utf-8")
    strict_json(tmp_path / "wf" / "results.json")
    with pytest.raises(dl.DataError, match="shorter than one fold"):
        bt.run_walk_forward(cfg, START, "2024-01-02", out_root=tmp_path, store=store)


def test_benchmark(store, cfg):
    out = bt.benchmark(cfg, get_regime(cfg, "test"), n_configs=9, store=store)
    assert out["configurations"] == 9 and out["coins"] == 2 and out["models_trained"] == 12
    assert out["simulations"] == 18 and out["train_seconds"] > 0 and out["simulations_per_second"] > 0


def test_missing_data_gives_a_clear_error(tmp_path, cfg):
    with pytest.raises(dl.DataError, match="download it first"):
        bt.run_regime(cfg, custom_regime("empty", "2023-01-01", "2023-01-10"), store=tmp_path)
    with pytest.raises(ValueError, match="no regime"):
        bt.run_experiment(cfg, [], out_root=tmp_path, store=tmp_path)
    with pytest.raises(KeyError):
        bt.run_experiment(cfg, ["nope"], out_root=tmp_path, store=tmp_path)


def test_a_window_with_missing_days_is_refused(tmp_path, frames, cfg):
    """A hole in one coin's data would be forward-filled into a flat price; the run must stop instead."""
    holed = dict(frames)
    holed["LAGA"] = frames["LAGA"].filter(pl.col("open_time") < date_to_ms("2024-01-03"))   # 2 of the 6 days
    write_store(tmp_path / "store", holed)
    with pytest.raises(dl.DataError, match="incomplete data for regime test: LAGA has 33%"):
        bt.run_regime(cfg, get_regime(cfg, "test"), store=tmp_path / "store")
    with pytest.raises(dl.DataError, match="incomplete data"):
        bt.run_walk_forward(cfg, START, END, out_root=tmp_path, store=tmp_path / "store")


def test_resuming_a_run_with_other_settings_is_refused(experiment, store):
    """Checkpoints hold numbers computed with one configuration; they must not be served for another."""
    dearer = load_config(overrides={**TEST_OVERRIDES, "fee_rate": 0.001})
    with pytest.raises(ValueError, match="different settings"):
        bt.run_experiment(dearer, ["test"], run_id="exp", out_root=experiment["out_root"], store=store,
                          write_report=False)
    # which controls are requested and how many models train at once do not change any stored number
    fewer = load_config(overrides=deep_merge(TEST_OVERRIDES, {"controls": [], "model": {"workers": 1}}))
    assert bt.config_fingerprint(fewer) == bt.config_fingerprint(experiment["cfg"])
    assert bt.config_fingerprint(dearer) != bt.config_fingerprint(experiment["cfg"])


def test_walk_forward_settings_are_validated():
    with pytest.raises(ValueError, match="step_days must not be smaller than test_days"):
        load_config(overrides={"walk_forward": {"train_days": 21, "test_days": 7, "step_days": 3}})
    with pytest.raises(ValueError, match="train_days must be at least 1"):
        load_config(overrides={"walk_forward": {"train_days": 0}})


def test_walk_forward_assessment_statuses(cfg):
    def wf(lag, bh, realistic, dsr=1.0, pbo=0.0):
        return {"mean_oos_return": lag, "mean_bh_return": bh, "mean_realistic_return": realistic,
                "realistic_scenario": "next_open_spread", "positive_folds": 5, "positive_folds_realistic": 1,
                "folds": [{}] * 6, "dsr": {"dsr": dsr, "n_trials": 17}, "pbo": {"pbo": pbo}}

    assert bt.assess_walk_forward(wf(59.0, -0.06, -0.9), cfg)["status"] == "paper_only"
    assert bt.assess_walk_forward(wf(0.4, 0.05, 0.2), cfg)["status"] == "survives"
    assert bt.assess_walk_forward(wf(0.4, 0.05, 0.2, dsr=0.3), cfg)["status"] == "paper_only"
    assert bt.assess_walk_forward(wf(0.01, 0.05, -0.2), cfg)["status"] == "no_edge"
    assert bt.assess_walk_forward(wf(0.4, 0.05, None), cfg)["status"] == "paper_only"


# ----------------------------------------------------------------------------- assessment logic
def fake_result(lag, bh, realistic, dsr=0.99, pbo=0.1):
    return {
        "baseline": {
            "mean_oos_return": lag, "mean_bh_return": bh, "realistic_scenario": "next_open_spread",
            "execution": [{"name": "next_open_spread", "reoptimized": {"mean_return": realistic}}],
            "dsr": {"dsr": dsr, "n_trials": 16}, "pbo": {"pbo": pbo},
        },
        "controls": {"shuffled_btc": {"mean_oos_return": 0.01}},
    }


@pytest.mark.parametrize("lag,bh,realistic,dsr,pbo,expected", [
    (1.20, 0.09, -0.20, 1.0, 0.0, "paper_only"),      # the real bull-regime picture
    (0.30, 0.05, 0.12, 0.99, 0.1, "survives"),
    (0.30, 0.05, 0.12, 0.40, 0.1, "paper_only"),      # fails the Deflated Sharpe check
    (0.30, 0.05, 0.12, 0.99, 0.8, "paper_only"),      # fails the overfitting check
    (0.02, 0.05, -0.10, 0.99, 0.1, "no_edge"),
    (-0.05, -0.20, -0.10, 0.99, 0.1, "no_edge"),      # losing less than buy-and-hold is not an edge
])
def test_assessment_statuses(cfg, lag, bh, realistic, dsr, pbo, expected):
    out = bt.assess_regime(fake_result(lag, bh, realistic, dsr, pbo), cfg)
    assert out["status"] == expected
    assert out["realistic_return"] == realistic and out["points"][0]["kind"] in ("good", "bad")
