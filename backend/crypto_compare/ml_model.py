"""LightGBM binary classifiers, used by the pipeline's training and the trade desk's forecasts.

Each model answers one yes-or-no question about what follows, such as "does the coin go on in
Bitcoin's direction?". Training is deterministic for a given seed and thread count.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np

DEFAULT_PARAMS = {"n_estimators": 100, "learning_rate": 0.1, "num_leaves": 31}
CALIBRATION_BINS = 20  # probability bins of width 0.05


class BinaryModel:
    """Thin wrapper around a LightGBM booster.

    If the training labels contain a single class there is nothing to learn; the model
    then predicts that class's frequency for every row instead of failing.
    """

    def __init__(self, params: dict | None = None, seed: int = 42, num_threads: int = 1,
                 feature_names: list[str] | None = None):
        self.params = {**DEFAULT_PARAMS, **(params or {})}
        self.seed = int(seed)
        self.num_threads = int(num_threads)
        self.feature_names = list(feature_names) if feature_names else None
        self.booster: lgb.Booster | None = None
        self.constant: float | None = None
        self.n_train = 0
        self.positive_rate = float("nan")

    # ------------------------------------------------------------------ training
    def fit(self, features: np.ndarray, labels: np.ndarray) -> "BinaryModel":
        features = np.ascontiguousarray(features, dtype=np.float64)
        labels = np.asarray(labels).astype(np.int32)
        self.n_train = int(len(labels))
        if self.n_train == 0:
            self.constant, self.positive_rate = 0.0, float("nan")
            return self
        self.positive_rate = float(labels.mean())
        if labels.min() == labels.max():
            self.constant = self.positive_rate
            return self

        params = dict(self.params)
        rounds = int(params.pop("n_estimators", 100))
        params.update({
            "objective": "binary",
            "verbose": -1,
            "seed": self.seed,
            "deterministic": True,
            "force_col_wise": True,
            "num_threads": self.num_threads,
        })
        dataset = lgb.Dataset(features, label=labels, feature_name=self.feature_names or "auto",
                              free_raw_data=True)
        self.booster = lgb.train(params, dataset, num_boost_round=rounds)
        self.constant = None
        return self

    # ------------------------------------------------------------------ inference
    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        """Probability that the label is 1, one value per row."""
        features = np.ascontiguousarray(features, dtype=np.float64)
        if self.booster is None:
            return np.full(features.shape[0], 0.0 if self.constant is None else self.constant)
        return np.asarray(self.booster.predict(features, num_threads=self.num_threads), dtype=np.float64)

    def predict(self, features: np.ndarray) -> np.ndarray:
        """Hard 0/1 decision (probability above one half)."""
        return (self.predict_proba(features) > 0.5).astype(np.int8)

    def importance(self) -> dict[str, float]:
        """Share of the model's total split gain owed to each input; empty when nothing was learned."""
        if self.booster is None:
            return {}
        gain = np.asarray(self.booster.feature_importance(importance_type="gain"), dtype=np.float64)
        names = self.feature_names or self.booster.feature_name()
        total = float(gain.sum())
        return {name: (float(g) / total if total > 0 else 0.0) for name, g in zip(names, gain)}

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        return {
            "constant": self.constant,
            "model": self.booster.model_to_string() if self.booster is not None else None,
            "feature_names": self.feature_names,
            "n_train": self.n_train,
            "positive_rate": self.positive_rate,
            "params": self.params,
            "seed": self.seed,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any], num_threads: int = 1) -> "BinaryModel":
        model = cls(payload.get("params"), payload.get("seed", 42), num_threads, payload.get("feature_names"))
        model.constant = payload.get("constant")
        model.n_train = int(payload.get("n_train", 0))
        model.positive_rate = payload.get("positive_rate", float("nan"))
        if payload.get("model"):
            model.booster = lgb.Booster(model_str=payload["model"])
        return model

    def save(self, path: str | Path) -> None:
        from .utils import write_json

        write_json(Path(path), self.to_dict())

    @classmethod
    def load(cls, path: str | Path, num_threads: int = 1) -> "BinaryModel":
        from .utils import read_json

        return cls.from_dict(read_json(Path(path)), num_threads)


def calibration_table(labels: np.ndarray, proba: np.ndarray, n_bins: int = CALIBRATION_BINS) -> dict[str, list]:
    """Predicted probability against what happened, in equal-width probability bins.

    ``count`` is the number of rows whose prediction fell in a bin, ``mean_predicted`` their average
    prediction and ``positive_rate`` the share of them whose label was 1 (``None`` for an empty bin).
    A model is well calibrated when the last two agree.
    """
    y = np.asarray(labels, dtype=np.float64)
    p = np.asarray(proba, dtype=np.float64)
    which = np.clip((p * n_bins).astype(np.int64), 0, n_bins - 1)  # a prediction of exactly 1 joins the last bin
    count = np.bincount(which, minlength=n_bins)
    sum_p = np.bincount(which, weights=p, minlength=n_bins)
    sum_y = np.bincount(which, weights=y, minlength=n_bins)
    return {
        "edges": [round(k / n_bins, 6) for k in range(n_bins + 1)],
        "count": [int(c) for c in count],
        "mean_predicted": [float(s / c) if c else None for s, c in zip(sum_p, count)],
        "positive_rate": [float(s / c) if c else None for s, c in zip(sum_y, count)],
    }


def classification_scores(labels: np.ndarray, proba: np.ndarray) -> dict[str, Any]:
    """Accuracy, precision, base rate, AUC and calibration for rows with a known label (``labels >= 0``)."""
    labels = np.asarray(labels)
    proba = np.asarray(proba, dtype=np.float64)
    ok = labels >= 0
    y, p = labels[ok].astype(np.int32), proba[ok]
    if len(y) == 0:
        return {"n": 0, "accuracy": float("nan"), "precision": float("nan"),
                "base_rate": float("nan"), "predicted_rate": float("nan"), "auc": float("nan"),
                "calibration": None}
    pred = p > 0.5
    auc = float("nan")
    if y.min() != y.max():
        # Rank-based AUC (Mann-Whitney U); ties share their average rank.
        from scipy.stats import rankdata

        ranks = rankdata(p)
        n_pos = int(y.sum())
        n_neg = len(y) - n_pos
        auc = float((ranks[y == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))
    return {
        "n": int(len(y)),
        "accuracy": float((pred == (y == 1)).mean()),
        "precision": float(y[pred].mean()) if pred.any() else float("nan"),
        "base_rate": float(y.mean()),
        "predicted_rate": float(pred.mean()),
        "auc": auc,
        "calibration": calibration_table(y, p),
    }
