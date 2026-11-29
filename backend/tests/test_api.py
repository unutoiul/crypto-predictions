"""HTTP API: the FastAPI app driven through its test client against the synthetic store."""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from crypto_compare import data_loader as dl
from crypto_compare.utils import MS_PER_MINUTE

from conftest import SYMBOLS, fetcher


@pytest.fixture()
def client(workspace, config_file, monkeypatch):
    monkeypatch.setenv("CC_CONFIG", str(config_file))
    import main
    import settings
    from routes import data_routes

    monkeypatch.setattr(settings, "DATA_DIR", workspace / "data")
    monkeypatch.setattr(data_routes, "DATA_DIR", workspace / "data")
    with TestClient(main.app) as test_client:
        yield test_client


def wait_for(client, job_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/research/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish in time")


def test_app_starts_without_env_file_settings(client):
    """Regression: importing the app used to fail because routes read the env before .env was loaded."""
    info = client.get("/").json()
    assert info["status"] == "running" and "research" in info["endpoints"]
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["engine_version"]
    assert client.get("/docs").status_code == 200


def test_config_regimes_and_inventory(client):
    cfg = client.get("/api/research/config").json()
    assert cfg["leader"] == "BTC" and cfg["universe"]["small_caps"] == ["LAGA", "LAGB"]
    assert cfg["symbols"] == SYMBOLS and len(cfg["grid"]["entry"]) == 4
    assert {s["name"] for s in cfg["execution_scenarios"]} >= {"paper_close", "next_open_spread"}

    regimes = {r["name"]: r for r in client.get("/api/research/regimes").json()["regimes"]}
    assert regimes["test"]["ready"] is True and regimes["test"]["symbols_ready"] == 4
    assert regimes["test"]["coverage"]["BTC"]["coverage"] == 1.0
    assert regimes["bull"]["ready"] is False and regimes["bull"]["paper_thresholds"] == [0.0, -0.0001]

    inv = client.get("/api/research/inventory").json()
    assert inv["count"] == 4 and {s["symbol"] for s in inv["symbols"]} == set(SYMBOLS)


def test_analysis_job(client):
    resp = client.post("/api/research/analyze", json={"regime": "test", "n_boot": 5})
    assert resp.status_code == 202 and resp.json()["kind"] == "analysis"
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed", job
    stats = job["result"]
    assert stats["peak_lag"] == {"LAGA": -1, "LAGB": -1, "SYNC": 0}
    assert len(stats["xcorr"]["LAGA"]) == 11 and stats["regime"]["name"] == "test"
    assert any("LAGA follows BTC" in line["message"] for line in job["logs"])
    assert client.get("/api/research/stats").json()["analyses"] == ["test"]
    assert client.get("/api/research/stats/test").json()["isi"]["SYNC"] > 0.5
    assert client.get("/api/research/stats/nope").status_code == 404

    custom = client.post("/api/research/analyze", json={"start": "2024-01-01", "end": "2024-01-02",
                                                        "symbols": ["LAGA"], "with_var": False})
    done = wait_for(client, custom.json()["id"])
    assert done["status"] == "completed" and done["result"]["symbols"] == ["LAGA"] and "var" not in done["result"]


def test_analysis_of_missing_data_fails_with_a_message(client):
    resp = client.post("/api/research/analyze", json={"regime": "bull"})
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "failed" and "download it first" in job["error"]
    assert client.post("/api/research/analyze", json={}).status_code == 400
    assert client.post("/api/research/analyze", json={"regime": "nope"}).status_code == 404
    assert client.post("/api/research/analyze", json={"start": "2024-01-05", "end": "2024-01-01"}).status_code == 400


def test_backtest_job_and_run_lifecycle(client):
    resp = client.post("/api/research/backtest", json={"regimes": ["test"], "controls": ["shuffled_btc"],
                                                       "run_id": "api-run"})
    assert resp.status_code == 202, resp.text
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed", job.get("error")
    assert job["progress"] == 100 and job["result"]["run_id"] == "api-run"
    regime = job["result"]["regimes"][0]
    assert regime["name"] == "test" and regime["status"] in ("survives", "paper_only") and regime["has_models"]
    assert regime["paper_return"] > 0.1

    listing = client.get("/api/research/runs").json()
    assert listing["count"] == 1 and listing["runs"][0]["run_id"] == "api-run"
    full = client.get("/api/research/runs/api-run").json()
    assert set(full["regimes"]["test"]["controls"]) == {"shuffled_btc"}
    assert "equity" in full["regimes"]["test"]["baseline"]

    report = client.get("/api/research/runs/api-run/report")
    assert report.status_code == 200 and "Synthetic test regime" in report.text
    csv_file = client.get("/api/research/runs/api-run/files/performance.csv")
    assert csv_file.status_code == 200 and "LAGA" in csv_file.text
    assert client.get("/api/research/runs/api-run/files/secrets.txt").status_code == 404

    models = client.get("/api/research/models").json()
    assert models["count"] == 3 and {m["symbol"] for m in models["models"]} == {"LAGA", "LAGB", "SYNC"}
    assert all(m["run_id"] == "api-run" and m["entry_auc"] is not None for m in models["models"])
    assert client.get("/api/training/models").json()["count"] == 3

    jobs = client.get("/api/research/jobs", params={"kind": "backtest"}).json()
    assert jobs["jobs"][0]["status"] == "completed" and "logs" not in jobs["jobs"][0]
    tail = client.get(f"/api/research/jobs/{job['id']}", params={"logs_after": 3}).json()
    assert tail["log_count"] == len(job["logs"]) and len(tail["logs"]) == tail["log_count"] - 3

    training = client.get("/api/training/status").json()
    assert training["count"] >= 1 and training["jobs"][0]["status"] == "completed"
    assert client.get(f"/api/training/status/{job['id']}").json()["regimes"] == ["test"]

    assert client.delete("/api/research/runs/api-run").json()["success"] is True
    assert client.get("/api/research/runs/api-run").status_code == 404
    assert client.delete("/api/research/runs/api-run").status_code == 404


def test_backtest_request_validation(client):
    post = lambda body: client.post("/api/research/backtest", json=body)  # noqa: E731
    assert post({"regimes": []}).status_code == 400
    assert post({"regimes": ["nope"]}).status_code == 404
    assert post({"regimes": ["test"], "controls": ["tea_leaves"]}).status_code == 400
    assert post({"regimes": ["test"], "fee_rate": 0.5}).status_code == 422
    assert post({"regimes": ["test"], "run_id": "../evil"}).status_code == 400
    assert post({"regimes": ["test"], "selection": "vibes"}).status_code == 422
    missing = post({"regimes": ["bull"]})
    assert missing.status_code == 409 and "Download it first" in missing.json()["detail"]
    assert post({"mode": "walk_forward"}).status_code == 400


def test_walk_forward_job_through_the_training_route_and_api(client):
    resp = client.post("/api/research/backtest", json={"mode": "walk_forward", "start": "2024-01-01",
                                                       "end": "2024-01-06", "controls": []})
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed", job.get("error")
    assert job["result"]["mode"] == "walk_forward" and job["result"]["walk_forward"]["folds"] == 4

    started = client.post("/api/training/start", json={"regimes": ["test"], "controls": []})
    assert started.status_code == 202 and started.json()["check_status_at"].startswith("/api/training/status/")
    done = wait_for(client, started.json()["job_id"])
    assert done["status"] == "completed"
    assert client.get("/api/training/status/unknown").status_code == 404


def test_unknown_ids_and_path_traversal_are_rejected(client):
    assert client.get("/api/research/jobs/nope").status_code == 404
    assert client.get("/api/research/runs/nope").status_code == 404
    assert client.get("/api/research/runs/..%2F..%2Fsecret/report").status_code == 404
    assert client.get("/api/research/runs/stats-test").status_code == 404
    assert client.delete("/api/research/runs/..").status_code in (404, 405)
    assert client.get("/api/research/signals/live").status_code == 404        # nothing trained yet


def test_download_job(client, monkeypatch):
    calls = []

    def fake_download(symbols, start, end, **kwargs):
        calls.append((list(symbols), str(start), str(end)))
        kwargs["progress"](len(symbols), len(symbols), symbols[-1])
        return [{"symbol": s, "pair": s + "USDT", "months": [], "rows": 5, "missing_days": [],
                 "status": "missing" if s == "ZZZ" else "ok"} for s in symbols]

    monkeypatch.setattr(dl, "download", fake_download)
    resp = client.post("/api/research/download", json={"regimes": ["test"]})
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed" and job["result"]["problems"] == []
    assert calls == [(SYMBOLS, "2024-01-01", "2024-01-06")]

    resp = client.post("/api/research/download", json={"symbols": ["btc", "zzz"], "start": "2024-03-01",
                                                       "end": "2024-03-02"})
    job = wait_for(client, resp.json()["id"])
    assert job["result"]["problems"] == ["ZZZ"] and calls[-1][0] == ["BTC", "ZZZ"]
    assert client.post("/api/research/download", json={}).status_code == 400


def test_live_signals_from_saved_models(client, frames, monkeypatch):
    from crypto_compare import live

    resp = client.post("/api/research/backtest", json={"regimes": ["test"], "controls": [], "run_id": "live-run"})
    assert wait_for(client, resp.json()["id"])["status"] == "completed"

    def fake_fetch(pair, limit):
        sym = pair[:-4]
        if sym == "SYNC":
            return None                                   # e.g. delisted on Binance
        rows = frames[sym].tail(limit).to_dicts()
        return [[r["open_time"], r["open"], r["high"], r["low"], r["close"], r["volume"],
                 r["open_time"] + MS_PER_MINUTE - 1, r["quote_volume"], r["trades"], 0, 0, 0] for r in rows]

    monkeypatch.setattr(live, "fetch_recent_klines", fake_fetch)
    out = client.get("/api/research/signals/live").json()
    assert out["run_id"] == "live-run" and out["regime"] == "test" and out["leader"] == "BTC"
    by_symbol = {s["symbol"]: s for s in out["signals"]}
    assert "SYNC" not in by_symbol                        # no recent bars: left out of the read-out
    laga = by_symbol["LAGA"]
    assert laga["status"] == "ok" and 0 <= laga["p_entry"] <= 1 and laga["action"] in ("enter", "hold", "stay_out")
    btc_close = frames["BTC"]["close"].to_numpy()
    assert laga["leader_return"] == pytest.approx(np.log(btc_close[-1] / btc_close[-2]))
    assert laga["price"] == pytest.approx(frames["LAGA"]["close"][-1])
    # the planted rule: the alt follows the leader's last move
    assert laga["entry"] == (laga["leader_return"] > 0.0003) or abs(laga["leader_return"]) < 0.0006
    assert client.get("/api/research/signals/live", params={"run_id": "nope"}).status_code == 404


def test_import_csv_endpoint(client, workspace):
    (workspace / "data" / "ETH-USDT_1m_2026-02-11_to_2026-02-11.csv").write_text(
        "timestamp,datetime,open,high,low,close,volume,quote_volume,trades\n1770768000000,x,1,2,0.5,1.5,10,15,7\n",
        encoding="utf-8")
    (workspace / "data" / "ETH-USDT_5m_2026-02-11_to_2026-02-11.csv").write_text("timestamp\n1\n", encoding="utf-8")
    out = client.post("/api/research/import-csv").json()
    assert [i["pair"] for i in out["imported"]] == ["ETHUSDT"] and out["skipped"] == []
    assert dl.load_klines("ETH", "2026-02-11", "2026-02-11").height == 1


# ----------------------------------------------------------------------------- pre-existing data routes
def write_csv(folder, name, closes):
    lines = ["timestamp,datetime,open,high,low,close,volume,quote_volume,trades"]
    for i, c in enumerate(closes):
        lines.append(f"{1770768000000 + i * 60000},x,{c},{c},{c},{c},1,1,1")
    (folder / name).write_text("\n".join(lines), encoding="utf-8")


def test_data_list_correlations_and_safe_delete(client, workspace):
    data = workspace / "data"
    rng = np.random.default_rng(0)
    btc = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, 300)))
    write_csv(data, "BTC-USDT_1m_2026-02-11_to_2026-02-11.csv", btc)
    write_csv(data, "ALT-USDT_1m_2026-02-11_to_2026-02-11.csv", btc * 2)
    files = client.get("/api/data/list").json()
    assert files["count"] == 2 and {f["symbol"] for f in files["files"]} == {"BTC", "ALT"}
    corr = client.get("/api/data/correlations", params={"base": "BTC", "alts": "ALT"}).json()
    assert corr["correlations"][0]["symbol"] == "ALT" and corr["correlations"][0]["correlation"] == pytest.approx(1.0)

    keep = workspace / "keep.csv"
    keep.write_text("do not delete", encoding="utf-8")
    assert client.delete("/api/data/delete/..%5Ckeep.csv").status_code == 404
    assert client.delete("/api/data/delete/missing.csv").status_code == 404
    assert keep.exists()
    ok = client.delete("/api/data/delete/ALT-USDT_1m_2026-02-11_to_2026-02-11.csv")
    assert ok.status_code == 200 and client.get("/api/data/list").json()["count"] == 1


# ----------------------------------------------------------------------------- market screen
def test_market_universe_and_scan_job(client, frames, monkeypatch):
    from routes import market_routes

    now = int(time.time() * 1000)

    def tick(symbol, trades):
        return {"symbol": symbol, "lastPrice": "2", "priceChangePercent": "1", "quoteVolume": "1000",
                "count": trades, "closeTime": now}

    monkeypatch.setattr(market_routes, "_tickers", lambda: [
        tick("BTCUSDT", 900), tick("LAGAUSDT", 50), tick("SYNCUSDT", 700), tick("USDCUSDT", 800), tick("TSLABUSDT", 60)])
    monkeypatch.setattr(market_routes, "_tokenised_assets", lambda: frozenset({"TSLAB"}))
    monkeypatch.setattr(market_routes, "_recent_klines", fetcher(frames))

    universe = client.get("/api/market/universe").json()
    assert [c["symbol"] for c in universe["coins"]] == ["SYNC", "LAGA"] and universe["leaders"][0]["symbol"] == "BTC"
    assert universe["left_out"] == {"not_trading": 0, "pegged": 1, "tokenised": 1}

    resp = client.post("/api/market/scan")
    assert resp.status_code == 202 and resp.json()["kind"] == "scan"
    job = wait_for(client, resp.json()["id"])
    assert job["status"] == "completed", job
    result = job["result"]
    assert result["leaders"] == ["BTC"] and result["bars"] == market_routes.SCAN_BARS   # no ETH in the synthetic market
    assert len(result["results"]["LAGA"]["leaders"]["BTC"]["profile"]) == result["max_lag"] + 1
    assert result["results"]["LAGA"]["leaders"]["BTC"]["kind"] == "lagged"
    assert result["results"]["SYNC"]["leaders"]["BTC"]["kind"] == "immediate"
    assert any("1 of 2 coins still follow BTC one minute later; 0 more answer it 2 to 15 minutes later" in line["message"]
               for line in job["logs"])
    assert client.get("/api/research/jobs", params={"kind": "scan"}).json()["jobs"][0]["id"] == job["id"]

    # a second request while a scan is running joins it instead of querying Binance twice
    release = threading.Event()
    real = fetcher(frames)
    monkeypatch.setattr(market_routes, "_recent_klines", lambda pair, limit: release.wait(30) and real(pair, limit))
    first, second = client.post("/api/market/scan").json(), client.post("/api/market/scan").json()
    release.set()
    assert first["id"] == second["id"] and wait_for(client, first["id"])["status"] == "completed"

    def down():
        raise ConnectionError("network down")

    monkeypatch.setattr(market_routes, "_tickers", down)
    unreachable = client.get("/api/market/universe")
    assert unreachable.status_code == 502 and "network down" in unreachable.json()["detail"]
    failed = wait_for(client, client.post("/api/market/scan").json()["id"])
    assert failed["status"] == "failed" and "network down" in failed["error"]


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
