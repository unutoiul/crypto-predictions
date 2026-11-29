"""The coin ranking of step 1: every coin trading against USDT on Binance, by liquidity."""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from crypto_compare import market
from http_client import session as http
from settings import BINANCE_API_BASE

router = APIRouter()
logger = logging.getLogger(__name__)

# Binance's trading group for tokenised stocks and ETFs (TSLAB, SPYB, ...), as observed in November 2026.
# They track markets outside crypto, so the ranking leaves them out like the pegged assets.
TOKENISED_GROUP = "TRD_GRP_261"
TOKENISED_TTL_SECONDS = 12 * 3600
_tokenised: dict[str, Any] = {"at": 0.0, "assets": frozenset()}


def _tickers() -> list[dict[str, Any]]:
    response = http.get(f"{BINANCE_API_BASE}/ticker/24hr", timeout=20)
    response.raise_for_status()
    return response.json()


def _tokenised_assets() -> frozenset[str]:
    """Base assets in the tokenised-stock group. Refreshed twice a day; a failed refresh keeps the last answer."""
    if time.time() - _tokenised["at"] > TOKENISED_TTL_SECONDS:
        try:
            response = http.get(f"{BINANCE_API_BASE}/exchangeInfo", params={"symbolStatus": "TRADING"}, timeout=30)
            response.raise_for_status()
            assets = frozenset(s["baseAsset"] for s in response.json()["symbols"]
                               if any(TOKENISED_GROUP in group for group in s.get("permissionSets", [])))
            _tokenised.update(at=time.time(), assets=assets)
        except Exception as exc:
            logger.warning(f"could not refresh the tokenised-asset list: {exc}")
    return _tokenised["assets"]


@router.get("/universe")
def get_universe():
    """Every coin trading against USDT, ranked by 24-hour trade count and cut into liquidity tiers."""
    try:
        return market.build_universe(_tickers(), tokenised=_tokenised_assets())
    except Exception as exc:
        logger.error(f"market universe failed: {exc}")
        raise HTTPException(status_code=502, detail=f"could not reach Binance: {exc}")
