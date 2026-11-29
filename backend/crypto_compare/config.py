"""Configuration loading: ``config/default.yaml`` deep-merged with user overrides.

Two sections are read: ``pipeline`` (the four steps after the download) and ``desk`` (the market
context of the Live Dashboard).
"""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

from .utils import base_asset, config_dir

SECTIONS = ("pipeline", "desk")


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
    """Normalise symbols and fail early on values the app cannot use."""
    missing = [name for name in SECTIONS if not isinstance(cfg.get(name), dict)]
    if missing:
        raise ValueError(f"the configuration needs the sections: {', '.join(missing)}")
    pipeline = cfg["pipeline"]
    pipeline["leader"] = base_asset(pipeline["leader"])
    pipeline["coins"] = [c for c in (base_asset(s) for s in pipeline.get("coins") or []) if c != pipeline["leader"]]
    if not 0 <= float(pipeline["cost_bps"]) <= 200:
        raise ValueError("pipeline.cost_bps must be between 0 and 200")
    for key in ("min_train_days", "test_days", "history_days"):
        if int(pipeline[key]) < 1:
            raise ValueError(f"pipeline.{key} must be at least 1")
    return cfg
