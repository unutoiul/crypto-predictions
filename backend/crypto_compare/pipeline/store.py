"""Saved studies, trainings and strategies: one folder each under ``reports/pipeline``.

Every document names the one it was made from (``analysis_id``, ``training_id``), so a
strategy can be traced back to its patterns and those to their study.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from ..utils import read_json, reports_dir, utc_now, write_json

KINDS = {"analysis": ("analyses", "a"), "training": ("trainings", "t"), "strategy": ("strategies", "s")}
PARENT = {"training": ("analysis", "analysis_id"), "strategy": ("training", "training_id")}
ID_PATTERN = re.compile(r"^[ats]-[0-9]{8}-[0-9]{6}(-[0-9]+)?$")
DOCUMENT = "document.json"


def root(base: Path | None = None) -> Path:
    return (base or reports_dir()) / "pipeline"


def folder(kind: str, item_id: str, base: Path | None = None) -> Path:
    return root(base) / KINDS[kind][0] / item_id


def valid_id(kind: str, item_id: str) -> bool:
    return bool(ID_PATTERN.match(item_id or "")) and item_id[0] == KINDS[kind][1]


def new_id(kind: str, base: Path | None = None) -> str:
    """A fresh id such as ``a-20261129-153012``; a suffix is added if that second is taken."""
    stem = f"{KINDS[kind][1]}-{utc_now():%Y%m%d-%H%M%S}"
    item_id, n = stem, 1
    while folder(kind, item_id, base).exists():
        n += 1
        item_id = f"{stem}-{n}"
    return item_id


def save(kind: str, document: dict[str, Any], base: Path | None = None) -> Path:
    path = folder(kind, document["id"], base)
    write_json(path / DOCUMENT, document)
    return path


def load(kind: str, item_id: str, base: Path | None = None) -> dict[str, Any] | None:
    if not valid_id(kind, item_id):
        return None
    path = folder(kind, item_id, base) / DOCUMENT
    return read_json(path) if path.exists() else None


def listing(kind: str, base: Path | None = None) -> list[dict[str, Any]]:
    """The summary of every saved document of a kind, newest first."""
    out = []
    home = root(base) / KINDS[kind][0]
    if not home.exists():
        return out
    for path in home.glob(f"*/{DOCUMENT}"):
        try:
            document = read_json(path)
            out.append({"id": document["id"], "created_at": document.get("created_at"),
                        **{key: document[key] for key in ("analysis_id", "training_id", "name") if key in document},
                        **(document.get("summary") or {})})
        except Exception:   # a half-written folder must not break the listing
            continue
    return sorted(out, key=lambda item: item.get("created_at") or "", reverse=True)


def children(kind: str, item_id: str, base: Path | None = None) -> list[str]:
    """Ids of the documents made from this one (trainings of a study, strategies of a training)."""
    for child, (parent, key) in PARENT.items():
        if parent == kind:
            return [item["id"] for item in listing(child, base) if item.get(key) == item_id]
    return []


def delete(kind: str, item_id: str, base: Path | None = None) -> bool:
    if not valid_id(kind, item_id):
        return False
    path = folder(kind, item_id, base)
    if not (path / DOCUMENT).exists():
        return False
    shutil.rmtree(path)
    return True
