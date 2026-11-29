"""Configuration loading: ``config/default.yaml`` deep-merged with user overrides."""
from __future__ import annotations

import copy
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from .utils import base_asset, config_dir, parse_date

KNOWN_CONTROLS = ("shuffled_btc", "random_labels", "alt_only", "leader_only", "eth_leader")
KNOWN_FEATURE_SETS = ("paper", "extended", "alt_only", "leader_only")


def deep_merge(base: dict, override: dict | None) -> dict:
    """Return ``base`` updated with ``override``; nested dicts merge, everything else replaces."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """Load the default config, then apply an optional YAML file and a dict of overrides."""
    with open(config_dir() / "default.yaml", "r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    path = path or os.getenv("CC_CONFIG")  # server-wide override file for the web API
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            cfg = deep_merge(cfg, yaml.safe_load(fh) or {})
    cfg = deep_merge(cfg, overrides)
    return validate_config(cfg)


def validate_config(cfg: dict) -> dict:
    """Normalise symbols and fail early on values the engine cannot use."""
    cfg["leader"] = base_asset(cfg["leader"], cfg.get("quote", "USDT"))
    uni = cfg["universe"]
    uni["small_caps"] = [base_asset(s) for s in uni.get("small_caps", [])]
    uni["references"] = [base_asset(s) for s in uni.get("references", []) if base_asset(s) not in uni["small_caps"]]
    if not uni["small_caps"]:
        raise ValueError("universe.small_caps must list at least one coin")
    if cfg["leader"] in uni["small_caps"] + uni["references"]:
        raise ValueError("the leader cannot also be a traded coin")

    grid = cfg["grid"]
    grid["entry"] = [float(v) for v in grid["entry"]]
    grid["hold"] = [float(v) for v in grid["hold"]]
    if not grid["entry"] or not grid["hold"]:
        raise ValueError("grid.entry and grid.hold must not be empty")

    cfg["fee_rate"] = float(cfg["fee_rate"])
    if not 0 <= cfg["fee_rate"] < 0.05:
        raise ValueError("fee_rate must be a fraction such as 0.0002")

    mode = cfg["selection"]["mode"]
    if mode not in ("in_sample", "validation"):
        raise ValueError("selection.mode must be 'in_sample' or 'validation'")
    if not 0.05 <= float(cfg["selection"]["validation_fraction"]) <= 0.5:
        raise ValueError("selection.validation_fraction must be between 0.05 and 0.5")

    if cfg["model"]["feature_set"] not in ("paper", "extended"):
        raise ValueError("model.feature_set must be 'paper' or 'extended'")

    unknown = [c for c in cfg.get("controls") or [] if c not in KNOWN_CONTROLS]
    if unknown:
        raise ValueError(f"unknown controls: {unknown}; choose from {list(KNOWN_CONTROLS)}")
    cfg["controls"] = list(cfg.get("controls") or [])

    names = [s["name"] for s in cfg.get("execution_scenarios") or []]
    if len(names) != len(set(names)):
        raise ValueError("execution scenario names must be unique")
    names = [e["name"] for e in cfg.get("exits") or []]
    if len(names) != len(set(names)):
        raise ValueError("exit rule names must be unique")

    wf = cfg["walk_forward"]
    for key in ("train_days", "test_days", "step_days"):
        wf[key] = int(wf[key])
        if wf[key] < 1:
            raise ValueError(f"walk_forward.{key} must be at least 1")
    if wf["step_days"] < wf["test_days"]:
        raise ValueError("walk_forward.step_days must not be smaller than test_days: "
                         "overlapping test periods would be counted twice in the stitched result")

    for name, regime in cfg.get("regimes", {}).items():
        start, end = parse_date(regime["start"]), parse_date(regime["end"])
        if end <= start:
            raise ValueError(f"regime {name}: end must be after start")
        regime["start"], regime["end"] = start.isoformat(), end.isoformat()
    return cfg


def get_regime(cfg: dict, name: str) -> dict:
    """Regime definition with parsed dates: ``{name, label, start, end}``."""
    if name not in cfg["regimes"]:
        raise KeyError(f"unknown regime '{name}'; available: {sorted(cfg['regimes'])}")
    raw = cfg["regimes"][name]
    return {
        "name": name,
        "label": raw.get("label", name),
        "start": parse_date(raw["start"]),
        "end": parse_date(raw["end"]),
    }


def custom_regime(name: str, start: Any, end: Any, label: str | None = None) -> dict:
    return {"name": name, "label": label or name, "start": parse_date(start), "end": parse_date(end)}


def traded_coins(cfg: dict) -> list[str]:
    """Coins the strategy is evaluated on: small caps first, then the references."""
    return list(cfg["universe"]["small_caps"]) + list(cfg["universe"]["references"])


def all_symbols(cfg: dict) -> list[str]:
    """Every base asset a run needs, leader first."""
    out = [cfg["leader"]]
    for coin in traded_coins(cfg):
        if coin not in out:
            out.append(coin)
    return out


def split_dates(regime: dict, oos_days: int) -> tuple[date, date, date]:
    """(in-sample start, out-of-sample start, end) for a regime; the last ``oos_days`` are OOS."""
    start, end = regime["start"], regime["end"]
    oos_start = end - timedelta(days=oos_days - 1)
    if oos_start <= start:
        raise ValueError(f"regime {regime['name']} is too short for {oos_days} out-of-sample days")
    return start, oos_start, end
