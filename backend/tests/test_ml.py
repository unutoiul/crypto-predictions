"""LightGBM wrapper: learns trivial rules, is deterministic, survives degenerate labels."""
from __future__ import annotations

import numpy as np
import pytest

from crypto_compare.ml_model import BinaryModel, calibration_table, classification_scores


def trivial(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(0, 1, (n, 2))
    y = (X[:, 0] > 0).astype(int)
    return X, y


def test_learns_a_trivial_rule():
    X, y = trivial()
    model = BinaryModel({"n_estimators": 30}, seed=1, feature_names=["a", "b"]).fit(X[:2000], y[:2000])
    pred = model.predict(X[2000:])
    assert (pred == y[2000:]).mean() > 0.97
    assert set(np.unique(pred)) <= {0, 1} and pred.dtype == np.int8
    proba = model.predict_proba(X[2000:])
    assert proba.min() >= 0 and proba.max() <= 1
    assert model.n_train == 2000 and model.positive_rate == pytest.approx(y[:2000].mean())


def test_pure_noise_is_not_predictable():
    rng = np.random.default_rng(1)
    X = rng.normal(0, 1, (6000, 2))
    y = rng.integers(0, 2, 6000)
    model = BinaryModel({"n_estimators": 30}).fit(X[:4000], y[:4000])
    scores = classification_scores(y[4000:], model.predict_proba(X[4000:]))
    assert 0.45 < scores["auc"] < 0.55


@pytest.mark.parametrize("value", [0, 1])
def test_single_class_labels_give_a_constant_model(value):
    X, _ = trivial(200)
    model = BinaryModel().fit(X, np.full(200, value))
    assert model.booster is None
    assert (model.predict(X) == value).all()
    assert (model.predict_proba(X) == float(value)).all()


def test_empty_training_set_predicts_zero():
    model = BinaryModel().fit(np.zeros((0, 2)), np.zeros(0))
    assert model.predict(np.zeros((3, 2))).tolist() == [0, 0, 0]


def test_training_is_deterministic_and_independent_of_thread_count():
    X, y = trivial()
    a = BinaryModel({"n_estimators": 25}, seed=42, num_threads=1).fit(X, y).predict_proba(X)
    b = BinaryModel({"n_estimators": 25}, seed=42, num_threads=1).fit(X, y).predict_proba(X)
    c = BinaryModel({"n_estimators": 25}, seed=42, num_threads=2).fit(X, y).predict_proba(X)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_allclose(a, c, atol=1e-12)


def test_save_and_load_round_trip(tmp_path):
    X, y = trivial()
    model = BinaryModel({"n_estimators": 15}, seed=3, feature_names=["leader_ret_1", "alt_ret_1"]).fit(X, y)
    path = tmp_path / "model.json"
    model.save(path)
    loaded = BinaryModel.load(path)
    np.testing.assert_allclose(model.predict_proba(X), loaded.predict_proba(X), atol=1e-12)
    assert loaded.feature_names == ["leader_ret_1", "alt_ret_1"] and loaded.n_train == model.n_train

    constant = BinaryModel().fit(X, np.ones(len(X)))
    constant.save(path)
    assert (BinaryModel.load(path).predict(X) == 1).all()


def test_nan_features_do_not_crash():
    X, y = trivial(500)
    X[::7, 0] = np.nan
    model = BinaryModel({"n_estimators": 10}).fit(X, y)
    assert np.isfinite(model.predict_proba(X)).all()


def test_classification_scores():
    y = np.array([0, 0, 1, 1])
    perfect = classification_scores(y, np.array([0.1, 0.2, 0.8, 0.9]))
    assert perfect["auc"] == 1.0 and perfect["accuracy"] == 1.0 and perfect["precision"] == 1.0
    assert perfect["base_rate"] == 0.5 and perfect["predicted_rate"] == 0.5
    inverted = classification_scores(y, np.array([0.9, 0.8, 0.2, 0.1]))
    assert inverted["auc"] == 0.0 and inverted["accuracy"] == 0.0
    assert classification_scores(y, np.full(4, 0.3))["auc"] == 0.5          # ties: no ranking information
    assert np.isnan(classification_scores(y, np.full(4, 0.3))["precision"])  # nothing predicted positive
    masked = classification_scores(np.array([-1, 0, 1, -1]), np.array([0.9, 0.1, 0.9, 0.1]))
    assert masked["n"] == 2 and masked["accuracy"] == 1.0                    # unknown labels are ignored
    assert np.isnan(classification_scores(np.array([1, 1]), np.array([0.6, 0.7]))["auc"])
    assert classification_scores(np.array([-1]), np.array([0.5]))["n"] == 0
    assert classification_scores(np.array([-1]), np.array([0.5]))["calibration"] is None


def test_calibration_table_compares_predictions_with_outcomes():
    labels = np.array([0, 1, 1, 1, 0, 1])
    table = calibration_table(labels, np.array([0.02, 0.52, 0.53, 0.54, 0.97, 1.0]), n_bins=20)
    assert table["edges"][0] == 0.0 and table["edges"][-1] == 1.0 and len(table["edges"]) == 21
    assert table["count"][0] == 1 and table["count"][10] == 3 and table["count"][19] == 2   # 1.0 joins the last bin
    assert sum(table["count"]) == 6
    assert table["mean_predicted"][10] == pytest.approx(0.53) and table["positive_rate"][10] == 1.0
    assert table["positive_rate"][19] == 0.5 and table["positive_rate"][0] == 0.0
    assert table["positive_rate"][5] is None and table["mean_predicted"][5] is None           # empty bin


def test_importance_names_the_input_the_model_uses():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(4000, 2))
    y = (X[:, 1] > 0).astype(int)                       # only the second input matters
    model = BinaryModel({"n_estimators": 20}, feature_names=["noise", "signal"]).fit(X, y)
    shares = model.importance()
    assert set(shares) == {"noise", "signal"} and sum(shares.values()) == pytest.approx(1.0)
    assert shares["signal"] > 0.95
    assert BinaryModel.from_dict(model.to_dict()).importance() == pytest.approx(shares)
    assert BinaryModel().fit(X[:50], np.ones(50)).importance() == {}     # a constant model learned nothing
