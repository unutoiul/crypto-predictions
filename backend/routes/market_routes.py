"""Live market screen routes: the liquidity ranking and the whole-market lead-lag scan.

The scan is a background job like the other long operations; poll ``/api/research/jobs/{id}``.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from crypto_compare import market
from crypto_compare.jobs import JobHandle
from crypto_compare.utils import to_jsonable
from http_client import session as http
from routes.research_routes import jobs
from settings import BINANCE_API_BASE

router = APIRouter()
logger = logging.getLogger(__name__)

# Binance's trading group for tokenised stocks and ETFs (TSLAB, SPYB, ...), as observed in November 2026.
# They track markets outside crypto, so the screen leaves them out like the pegged assets.
TOKENISED_GROUP = "TRD_GRP_261"
TOKENISED_TTL_SECONDS = 12 * 3600
_tokenised: dict[str, Any] = {"at": 0.0, "assets": frozenset()}


# --------------------------------------------------------------------------- Binance calls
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


SCAN_BARS = 3000     # two days of minutes: a 15-minute lag profile needs more than the 1,000 one request gives
PAGE = 1000          # the most klines Binance returns per request


def _recent_klines(pair: str, limit: int) -> list[list[Any]] | None:
    """The latest ``limit`` one-minute klines, oldest first, page by page; ``None`` when the pair is not trading."""
    rows: list[list[Any]] = []
    end: int | None = None
    while len(rows) < limit:
        params: dict[str, Any] = {"symbol": pair, "interval": "1m", "limit": min(PAGE, limit - len(rows))}
        if end is not None:
            params["endTime"] = end
        response = http.get(f"{BINANCE_API_BASE}/klines", params=params, timeout=15)
        if response.status_code in (400, 404):
            return None if not rows else rows
        response.raise_for_status()
        page = response.json()
        rows = page + rows
        if len(page) < params["limit"]:
            break                       # listed less than ``limit`` minutes ago
        end = int(page[0][0]) - 1
    return rows


def _universe() -> dict[str, Any]:
    return market.build_universe(_tickers(), tokenised=_tokenised_assets())


# --------------------------------------------------------------------------- routes
@router.get("/universe")
def get_universe():
    """Every coin trading against USDT, ranked by 24-hour trade count and cut into liquidity tiers."""
    try:
        return _universe()
    except Exception as exc:
        logger.error(f"market universe failed: {exc}")
        raise HTTPException(status_code=502, detail=f"could not reach Binance: {exc}")


@router.post("/scan", status_code=202)
def start_scan():
    """Measure how every coin lines up with BTC and ETH over the latest one-minute bars (background job)."""
    running = jobs.active("scan")
    if running:
        return running[0]

    def work(job: JobHandle) -> dict:
        job.progress(0.02, "listing coins", "24-hour tickers")
        symbols = [coin["symbol"] for coin in _universe()["coins"]]
        job.log(f"{len(symbols)} coins trading against USDT")
        out = market.lead_lag(
            symbols, market.LEADERS, _recent_klines, bars=SCAN_BARS,
            progress=lambda done, total, sym: job.progress(0.05 + 0.95 * done / total, "measuring",
                                                           f"{done} of {total} coins"),
        )
        if out.get("error"):
            raise RuntimeError(out["error"])
        for leader in out["leaders"]:
            late = sum(r["leaders"][leader]["kind"] == "lagged" for r in out["results"].values())
            slow = sum(r["leaders"][leader]["kind"] == "slow" for r in out["results"].values())
            job.log(f"{late} of {len(out['results'])} coins still follow {leader} one minute later; "
                    f"{slow} more answer it 2 to {out['max_lag']} minutes later")
        return to_jsonable(out)

    return jobs.submit("scan", "Market lead-lag scan", work, pool="light")
