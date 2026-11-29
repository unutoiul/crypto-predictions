"""Runtime settings, read once from the environment / ``.env``.

Importing this module first guarantees the ``.env`` file is loaded before any route
module reads a setting, and every value has a working default so a fresh checkout
without a ``.env`` still starts.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env")

BINANCE_API_BASE = (os.getenv("BINANCE_API_BASE") or "https://api.binance.com/api/v3").rstrip("/")
os.environ.setdefault("BINANCE_API_BASE", BINANCE_API_BASE)  # the research engine reads it too

API_HOST = os.getenv("API_HOST") or "0.0.0.0"
API_PORT = int(os.getenv("API_PORT") or os.getenv("PORT") or 8000)  # hosts such as Railway set PORT
LOG_LEVEL = (os.getenv("LOG_LEVEL") or "INFO").upper()

DATA_DIR = Path(os.getenv("CC_DATA_DIR") or BACKEND_DIR / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
