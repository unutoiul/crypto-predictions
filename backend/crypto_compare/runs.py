"""Finished runs on disk: listing, summaries, saved models, deletion."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .utils import read_json, reports_dir

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
REPORT_FILES = ("report.html", "performance.csv", "grid_search.csv", "execution.csv", "exits.csv",
                "controls.csv", "folds.csv", "results.json")

_summary_cache: dict[str, tuple[float, dict]] = {}


def valid_run_id(run_id: str) -> bool:
    return bool(RUN_ID_PATTERN.match(run_id or "")) and ".." not in run_id


def run_dir(run_id: str, root: Path | None = None) -> Path | None:
    """Directory of a finished run, or ``None`` if the id is malformed or unknown."""
    if not valid_run_id(run_id):
        return None
    path = (root or reports_dir()) / run_id
    return path if (path / "results.json").exists() else None


def summarize_run(results: dict[str, Any]) -> dict[str, Any]:
    """Small, list-friendly view of a results document."""
    cfg = results.get("config") or {}
    regimes = []
    for name, res in (results.get("regimes") or {}).items():
        base, assess = res["baseline"], res.get("assessment") or {}
        regimes.append({
            "name": name, "label": res["regime"]["label"], "start": res["regime"]["start"],
            "end": res["regime"]["end"], "status": assess.get("status"), "headline": assess.get("headline"),
            "entry": base["best"]["entry"], "hold": base["best"]["hold"],
            "paper_thresholds": (res.get("paper") or {}).get("thresholds"),
            "paper_return": base["mean_oos_return"], "bh_return": base["mean_bh_return"],
            "realistic_return": assess.get("realistic_return"),
            "dsr": base["dsr"].get("dsr"), "pbo": base["pbo"].get("pbo"),
            "has_models": bool(base.get("models")),
        })
    wf = results.get("walk_forward")
    return {
        "run_id": results["run_id"], "mode": results.get("mode", "regimes"),
        "created_at": results.get("created_at"), "finished_at": results.get("finished_at"),
        "elapsed_seconds": results.get("elapsed_seconds"),
        "leader": cfg.get("leader"), "small_caps": (cfg.get("universe") or {}).get("small_caps"),
        "selection": (cfg.get("selection") or {}).get("mode"),
        "feature_set": (cfg.get("model") or {}).get("feature_set"), "fee_rate": cfg.get("fee_rate"),
        "regimes": regimes,
        "walk_forward": None if not wf else {
            "start": wf["start"], "end": wf["end"], "folds": len(wf["folds"]),
            "positive_folds": wf["positive_folds"], "mean_oos_return": wf["mean_oos_return"],
            "mean_bh_return": wf["mean_bh_return"], "dsr": wf["dsr"].get("dsr"), "pbo": wf["pbo"].get("pbo"),
            "mean_realistic_return": wf.get("mean_realistic_return"),
            "status": (wf.get("assessment") or {}).get("status"),
            "headline": (wf.get("assessment") or {}).get("headline"),
        },
        "files": sorted((results.get("files") or {}).values()),
    }


def list_runs(root: Path | None = None) -> list[dict[str, Any]]:
    """Summaries of every finished run, newest first."""
    root = root or reports_dir()
    out = []
    if not root.exists():
        return out
    for path in root.glob("*/results.json"):
        key = str(path)
        try:
            mtime = path.stat().st_mtime
            cached = _summary_cache.get(key)
            if cached and cached[0] == mtime:
                summary = cached[1]
            else:
                summary = summarize_run(read_json(path))
                _summary_cache[key] = (mtime, summary)
            out.append(summary)
        except Exception:  # a half-written or foreign folder must not break the listing
            continue
    return sorted(out, key=lambda r: r.get("created_at") or "", reverse=True)


def load_run(run_id: str, root: Path | None = None) -> dict[str, Any] | None:
    path = run_dir(run_id, root)
    return read_json(path / "results.json") if path else None


def delete_run(run_id: str, root: Path | None = None) -> bool:
    path = run_dir(run_id, root)
    if path is None:
        return False
    shutil.rmtree(path)
    _summary_cache.pop(str(path / "results.json"), None)
    return True


def list_models(root: Path | None = None) -> list[dict[str, Any]]:
    """Every saved entry / hold model pair, newest run first."""
    root = root or reports_dir()
    out = []
    for summary in list_runs(root):
        results = load_run(summary["run_id"], root)
        if not results:
            continue
        for name, res in (results.get("regimes") or {}).items():
            base = res["baseline"]
            for item in base.get("models") or []:
                sym = item["symbol"]
                coin = (base.get("coins") or {}).get(sym) or {}
                scores = coin.get("model") or {}
                out.append({
                    "run_id": summary["run_id"], "regime": name, "symbol": sym, "group": coin.get("group"),
                    "leader": base.get("leader"), "features": base.get("features"),
                    "entry_threshold": base["best"]["entry"], "hold_threshold": base["best"]["hold"],
                    "entry_auc": (scores.get("entry") or {}).get("auc"),
                    "entry_accuracy": (scores.get("entry") or {}).get("accuracy"),
                    "hold_auc": (scores.get("hold") or {}).get("auc"),
                    "hold_accuracy": (scores.get("hold") or {}).get("accuracy"),
                    "oos_lag_return": (coin.get("lag") or {}).get("total_return"),
                    "oos_bh_return": (coin.get("bh") or {}).get("total_return"),
                    "created_at": summary.get("created_at"),
                })
    return out


def latest_models_dir(run_id: str | None = None, regime: str | None = None,
                      root: Path | None = None) -> tuple[Path, str, str] | None:
    """(models folder, run id, regime) of the requested or most recent run that saved models."""
    root = root or reports_dir()
    candidates = [run_id] if run_id else [r["run_id"] for r in list_runs(root)]
    for rid in candidates:
        path = run_dir(rid, root) if rid else None
        if path is None:
            continue
        models_root = path / "models"
        if not models_root.exists():
            continue
        names = [regime] if regime else sorted(p.name for p in models_root.iterdir() if p.is_dir())
        for name in names:
            if valid_run_id(name) and any((models_root / name).glob("*.json")):
                return models_root / name, rid, name
    return None
