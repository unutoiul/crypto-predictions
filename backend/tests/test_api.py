"""HTTP API: the FastAPI app driven through its test client, with the network faked."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from crypto_compare import data_loader as dl


@pytest.fixture()
def client(workspace):
    import main

    with TestClient(main.app) as test_client:
        yield test_client


def wait_for(client, job_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish in time")


def test_app_starts_without_env_file_settings(client):
    """Regression: importing the app used to fail because routes read the env before .env was loaded."""
    info = client.get("/").json()
    assert info["status"] == "running" and set(info["endpoints"]) >= {"pipeline", "data", "jobs", "market", "desk"}
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["engine_version"] and health["active_jobs"] == 0
    assert client.get("/docs").status_code == 200


def test_only_the_five_steps_are_served(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert not [path for path in paths if path.startswith(("/api/research", "/api/training", "/api/pairs", "/api/chart"))]
    assert "/api/market/scan" not in paths and "/api/data/list" not in paths
    assert {"/api/data/download", "/api/jobs", "/api/jobs/{job_id}", "/api/market/universe"} <= paths


def test_download_job(client, monkeypatch):
    calls = []

    def fake_download(symbols, start, end, **kwargs):
        calls.append((list(symbols), str(start), str(end), dict(kwargs.get("starts") or {})))
        kwargs["progress"](len(symbols), len(symbols), symbols[-1])
        return [{"symbol": s, "pair": s + "USDT", "months": [], "rows": 5, "missing_days": [],
                 "status": "missing" if s == "ZZZ" else "ok"} for s in symbols]

    monkeypatch.setattr(dl, "download", fake_download)
    resp = client.post("/api/data/download", json={"symbols": ["btc", "zzz", "BTC"], "start": "2024-03-01",
                                                   "end": "2024-03-02"})
    assert resp.status_code == 202 and resp.json()["kind"] == "download"
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed" and job["result"]["problems"] == ["ZZZ"]
    assert calls[-1] == (["BTC", "ZZZ"], "2024-03-01", "2024-03-02", {})
    assert client.get("/api/jobs", params={"kind": "download"}).json()["jobs"][0]["id"] == job["id"]

    from datetime import date

    monkeypatch.setattr(dl, "listing_date", lambda sym: {"BTC": date(2017, 8, 17), "NEW": date(2024, 3, 2)}.get(sym))
    job = wait_for(client, client.post("/api/data/download", json={
        "symbols": ["BTC", "NEW", "GONE"], "start": "2017-01-01", "end": "2024-03-05", "from_listing": True}).json()["id"])
    assert calls[-1][3] == {"BTC": date(2017, 8, 17), "NEW": date(2024, 3, 2)}
    assert any("GONE: Binance does not list GONEUSDT" in line["message"] for line in job["logs"])

    for bad in ({"symbols": [], "start": "2024-03-01", "end": "2024-03-02"},
                {"symbols": ["BTC"], "start": "2024-03-02", "end": "2024-03-01"},
                {"symbols": ["BTC"], "start": "March", "end": "2024-03-01"}, {}):
        assert client.post("/api/data/download", json=bad).status_code in (400, 422)
    assert client.get("/api/jobs/nope").status_code == 404


def test_market_universe(client, monkeypatch):
    from routes import market_routes

    now = int(time.time() * 1000)

    def tick(symbol, trades):
        return {"symbol": symbol, "lastPrice": "2", "priceChangePercent": "1", "quoteVolume": "1000",
                "count": trades, "closeTime": now}

    monkeypatch.setattr(market_routes, "_tickers", lambda: [
        tick("BTCUSDT", 900), tick("LAGAUSDT", 50), tick("SYNCUSDT", 700), tick("USDCUSDT", 800), tick("TSLABUSDT", 60)])
    monkeypatch.setattr(market_routes, "_tokenised_assets", lambda: frozenset({"TSLAB"}))
    universe = client.get("/api/market/universe").json()
    assert [c["symbol"] for c in universe["coins"]] == ["SYNC", "LAGA"] and universe["leaders"][0]["symbol"] == "BTC"
    assert universe["left_out"] == {"not_trading": 0, "pegged": 1, "tokenised": 1}

    def down():
        raise ConnectionError("network down")

    monkeypatch.setattr(market_routes, "_tickers", down)
    unreachable = client.get("/api/market/universe")
    assert unreachable.status_code == 502 and "network down" in unreachable.json()["detail"]


def test_tokenised_assets_are_read_from_the_exchange_info_and_cached(monkeypatch):
    from routes import market_routes

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"symbols": [
                {"baseAsset": "TSLAB", "permissionSets": [["SPOT", market_routes.TOKENISED_GROUP]]},
                {"baseAsset": "QKC", "permissionSets": [["SPOT", "TRD_GRP_015"]]},
                {"baseAsset": "OLD"},
            ]}

    calls = []

    def get(url, **kwargs):
        calls.append(url)
        if len(calls) > 1:
            raise ConnectionError("network down")
        return Reply()

    monkeypatch.setattr(market_routes, "_tokenised", {"at": 0.0, "assets": frozenset()})
    monkeypatch.setattr(market_routes.http, "get", get)
    assert market_routes._tokenised_assets() == {"TSLAB"}
    assert market_routes._tokenised_assets() == {"TSLAB"} and len(calls) == 1       # answered from the cache
    market_routes._tokenised["at"] = 0.0                                             # the cache has expired ...
    assert market_routes._tokenised_assets() == {"TSLAB"} and len(calls) == 2       # ... and Binance is down
