"""Public data feeds of the trade desk. No keys, no accounts: every source is a free endpoint.

Binance spot      hourly and daily klines, 24-hour tickers
Binance futures   funding rates, open interest and the long / short account ratio of the perpetuals
alternative.me    the Crypto Fear & Greed index
CoinGecko         Bitcoin's share of the total market value
DefiLlama         total stablecoin supply
Yahoo Finance     dollar index, S&P 500, US 10-year yield, VIX (an unofficial endpoint: it can change)
ForexFactory      this week's economic calendar

Every function returns plain Python data and raises ``FeedError`` when its source cannot be read.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

FUTURES_BASE = "https://fapi.binance.com"
KLINE_PAGE = 1000
HOUR_MS = 3_600_000

_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0 (research client)"
_retry = Retry(total=3, connect=3, read=2, backoff_factor=0.6, status_forcelist=(429, 500, 502, 503, 504),
               allowed_methods=("GET",), raise_on_status=False)
_session.mount("https://", HTTPAdapter(max_retries=_retry, pool_connections=8, pool_maxsize=16))


class FeedError(RuntimeError):
    """A data source did not answer, or answered with something unusable."""


def _get(url: str, params: dict | None = None, *, timeout: float = 20, missing_ok: bool = False) -> Any:
    try:
        response = _session.get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise FeedError(f"{url.split('/')[2]} did not answer: {exc}") from exc
    if missing_ok and response.status_code in (400, 404):
        return None
    if response.status_code != 200:
        raise FeedError(f"{url.split('/')[2]} answered HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise FeedError(f"{url.split('/')[2]} sent something that is not JSON") from exc


def _spot_base() -> str:
    return (os.getenv("BINANCE_API_BASE") or "https://api.binance.com/api/v3").rstrip("/")


# --------------------------------------------------------------------------- Binance spot
def klines(pair: str, interval: str, start_ms: int, end_ms: int) -> list[list[Any]] | None:
    """Every kline of ``pair`` that opens in [start_ms, end_ms), oldest first; ``None`` for an unknown pair."""
    out: list[list[Any]] = []
    cursor = int(start_ms)
    while cursor < end_ms:
        page = _get(f"{_spot_base()}/klines", {"symbol": pair, "interval": interval, "startTime": cursor,
                                               "endTime": int(end_ms) - 1, "limit": KLINE_PAGE}, missing_ok=True)
        if page is None:
            return None
        if not page:
            break
        out.extend(page)
        cursor = int(page[-1][0]) + 1
        if len(page) < KLINE_PAGE:
            break
    return out


def recent_klines(pair: str, interval: str, limit: int) -> list[list[Any]] | None:
    """The latest ``limit`` klines of ``pair``, oldest first (the last one may still be forming); ``None`` for an unknown pair."""
    return _get(f"{_spot_base()}/klines", {"symbol": pair, "interval": interval, "limit": int(limit)}, missing_ok=True)


def tickers_24h() -> list[dict[str, Any]]:
    return _get(f"{_spot_base()}/ticker/24hr")


# --------------------------------------------------------------------------- Binance futures
def funding_history(pair: str, start_ms: int) -> list[tuple[int, float]]:
    """(time, rate) of every funding payment since ``start_ms``; a rate is paid every eight hours."""
    out: list[tuple[int, float]] = []
    cursor = int(start_ms)
    for _ in range(10):  # 1,000 payments a page is almost a year
        rows = _get(f"{FUTURES_BASE}/fapi/v1/fundingRate", {"symbol": pair, "startTime": cursor, "limit": 1000})
        out.extend((int(r["fundingTime"]), float(r["fundingRate"])) for r in rows)
        if len(rows) < 1000:
            break
        cursor = int(rows[-1]["fundingTime"]) + 1
    return out


def open_interest_history(pair: str, days: int = 30) -> list[tuple[int, float]]:
    """(time, open interest in USD) per day; Binance keeps about a month."""
    rows = _get(f"{FUTURES_BASE}/futures/data/openInterestHist", {"symbol": pair, "period": "1d", "limit": days})
    return [(int(r["timestamp"]), float(r["sumOpenInterestValue"])) for r in rows]


def long_short_ratio(pair: str, days: int = 30) -> list[tuple[int, float]]:
    """(time, share of accounts that are net long) per day."""
    rows = _get(f"{FUTURES_BASE}/futures/data/globalLongShortAccountRatio",
                {"symbol": pair, "period": "1d", "limit": days})
    return [(int(r["timestamp"]), float(r["longAccount"])) for r in rows]


# --------------------------------------------------------------------------- sentiment and market structure
def fear_greed(days: int = 0) -> list[tuple[int, float]]:
    """(time, index 0..100) per day, oldest first; ``days=0`` asks for the whole history."""
    data = _get("https://api.alternative.me/fng/", {"limit": days, "format": "json"})
    rows = [(int(r["timestamp"]) * 1000, float(r["value"])) for r in data.get("data", [])]
    return sorted(rows)


def market_share() -> dict[str, float]:
    """Bitcoin's and Ether's share of the total crypto market value, and that value's 24-hour change."""
    data = _get("https://api.coingecko.com/api/v3/global")["data"]
    return {"btc_dominance": float(data["market_cap_percentage"]["btc"]),
            "eth_dominance": float(data["market_cap_percentage"]["eth"]),
            "market_cap_change_24h": float(data["market_cap_change_percentage_24h_usd"])}


def stablecoin_supply() -> list[tuple[int, float]]:
    """(time, USD-pegged stablecoins in circulation) per day, oldest first."""
    rows = _get("https://stablecoins.llama.fi/stablecoincharts/all", timeout=30)
    return [(int(r["date"]) * 1000, float(r["totalCirculatingUSD"]["peggedUSD"])) for r in rows]


# --------------------------------------------------------------------------- traditional markets
def yahoo_daily(symbol: str, span: str = "2y") -> list[tuple[int, float]]:
    """(time, close) per trading day for a Yahoo Finance symbol such as ``^GSPC`` or ``DX-Y.NYB``."""
    data = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol, safe='')}",
                {"range": span, "interval": "1d"})
    try:
        result = data["chart"]["result"][0]
        closes = result["indicators"]["quote"][0]["close"]
        return [(int(t) * 1000, float(c)) for t, c in zip(result["timestamp"], closes) if c is not None]
    except (KeyError, IndexError, TypeError) as exc:
        raise FeedError(f"Yahoo Finance has no daily prices for {symbol}") from exc


# --------------------------------------------------------------------------- economic calendar
def calendar_week() -> list[dict[str, Any]]:
    """This week's scheduled releases: ``{title, country, time_ms, impact, forecast, previous}``."""
    out = []
    for row in _get("https://nfs.faireconomy.media/ff_calendar_thisweek.json"):
        try:
            when = datetime.fromisoformat(row["date"]).astimezone(timezone.utc)
        except (KeyError, ValueError):
            continue
        out.append({"title": row.get("title", ""), "country": row.get("country", ""),
                    "time_ms": int(when.timestamp() * 1000), "impact": row.get("impact", ""),
                    "forecast": row.get("forecast") or None, "previous": row.get("previous") or None})
    return out
