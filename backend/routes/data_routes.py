"""Step 1: download the one-minute price history of chosen coins from the Binance public archive.

The download is a background job; poll ``/api/jobs/{id}``. What is stored is listed, and can be
deleted, through ``/api/pipeline/options`` and ``/api/pipeline/stored/delete``.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from crypto_compare import data_loader
from crypto_compare.jobs import JobHandle
from crypto_compare.utils import base_asset, parse_date
from routes.jobs_routes import jobs

router = APIRouter()


class DownloadRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=1, max_length=500, description="Base assets, e.g. BTC, ETH")
    start: str = Field(..., description="First day, YYYY-MM-DD (UTC)")
    end: str = Field(..., description="Last day, YYYY-MM-DD (UTC)")
    force: bool = False
    from_listing: bool = Field(False, description="Start each symbol at its first day on Binance (or at start, if later)")
    interval: str = Field("1m", pattern="^(1m|1s)$", description="Bar length to download: one-minute or one-second")


@router.post("/download", status_code=202)
def start_download(req: DownloadRequest):
    """Fetch one-minute klines from the Binance public data archive (background job)."""
    try:
        start, end = parse_date(req.start), parse_date(req.end)
    except ValueError:
        raise HTTPException(status_code=400, detail="dates must be YYYY-MM-DD")
    if end < start:
        raise HTTPException(status_code=400, detail="end must not be before start")
    symbols = list(dict.fromkeys(base_asset(s) for s in req.symbols))

    def work(job: JobHandle) -> dict:
        starts: dict[str, Any] = {}
        if req.from_listing:
            job.progress(0.0, "finding listing dates", "")
            for sym in symbols:
                listed = data_loader.listing_date(sym)
                if listed is None:
                    job.log(f"{sym}: Binance does not list {sym}USDT")
                else:
                    starts[sym] = max(listed, start)
                    job.log(f"{sym}: on Binance since {listed}; downloading from {starts[sym]}")
        job.log(f"{start} to {end} ({len(symbols)} symbols, {'one-second' if req.interval == '1s' else 'one-minute'} bars)")
        # a month of one-second bars is 2.6 million rows a coin: two at a time keeps the memory in hand
        results = data_loader.download(
            symbols, start, end, force=req.force, log=job.log, starts=starts, interval=req.interval,
            max_workers=2 if req.interval == "1s" else 4,
            progress=lambda done, total, sym: job.progress(done / total, "downloading", f"{sym} ({done} of {total})"),
        )
        problems = [item["symbol"] for item in results if item["status"] != "ok"]
        for item in results:
            if item["status"] != "ok":
                job.log(f"{item['symbol']}: {item['status']} {item.get('error', '')}".strip())
        job.log("download finished" + (f"; problems with {', '.join(sorted(set(problems)))}" if problems else ""))
        return {"start": str(start), "end": str(end), "symbols": results, "problems": sorted(set(problems))}

    return jobs.submit("download", f"Download {start} to {end}" + (" (one-second bars)" if req.interval == "1s" else ""),
                       work, pool="light", meta={"symbols": symbols, "interval": req.interval})
