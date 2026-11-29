"""Data layer: parsing, timestamp units, storage, alignment, downloads (network mocked)."""
from __future__ import annotations

import io
import zipfile

import numpy as np
import polars as pl
import pytest

from crypto_compare import data_loader as dl
from crypto_compare.utils import MS_PER_MINUTE, date_to_ms, sha256_bytes

from conftest import END, START, SYMBOLS

T0_MS = 1709251200000  # 2024-03-01 00:00 UTC


def kline_csv(start: int, n: int, step: int, header: bool = False) -> bytes:
    lines = []
    if header:
        lines.append("open_time,open,high,low,close,volume,close_time,quote_volume,count,"
                     "taker_buy_volume,taker_buy_quote_volume,ignore")
    for i in range(n):
        t = start + i * step
        lines.append(f"{t},1.0,1.2,0.9,{1.0 + i * 0.01:.2f},100.0,{t + step - 1},110.0,{5 + i},50.0,55.0,0")
    return ("\n".join(lines) + "\n").encode()


def test_microsecond_timestamps_become_milliseconds():
    ms = np.array([T0_MS, T0_MS + 60_000])
    us = ms * 1000
    assert dl.normalize_open_time(ms).tolist() == ms.tolist()
    assert dl.normalize_open_time(us).tolist() == ms.tolist()


def test_parse_csv_without_header_in_milliseconds():
    df = dl.parse_kline_csv(kline_csv(T0_MS, 3, 60_000))
    assert df.columns == dl.STORE_COLUMNS
    assert df["open_time"].to_list() == [T0_MS, T0_MS + 60_000, T0_MS + 120_000]
    assert df["close"].to_list() == [1.0, 1.01, 1.02]
    assert df["trades"].to_list() == [5, 6, 7]


def test_parse_csv_in_microseconds_matches_milliseconds():
    """Binance switched spot archives to microseconds on 2025-01-01."""
    ms = dl.parse_kline_csv(kline_csv(T0_MS, 4, 60_000))
    us = dl.parse_kline_csv(kline_csv(T0_MS * 1000, 4, 60_000_000))
    assert us.equals(ms)


def test_parse_csv_with_header_row():
    df = dl.parse_kline_csv(kline_csv(T0_MS, 2, 60_000, header=True))
    assert df.height == 2 and df["open_time"][0] == T0_MS


def test_parse_empty_csv():
    assert dl.parse_kline_csv(b"").height == 0


def test_returns_match_manual_calculation(store):
    from crypto_compare.preprocessing import log_returns

    df = dl.load_klines("BTC", START, START, store=store)
    close = df["close"].to_numpy()
    r = log_returns(close)
    assert np.isnan(r[0])
    assert r[5] == pytest.approx(np.log(close[5] / close[4]))


def test_load_klines_is_inclusive_of_the_end_date(store):
    one_day = dl.load_klines("BTC", START, START, store=store)
    assert one_day.height == 1440
    two_days = dl.load_klines("BTC", START, "2024-01-02", store=store)
    assert two_days.height == 2880
    assert two_days["open_time"][0] == date_to_ms(START)
    assert dl.load_klines("NOPE", START, END, store=store).height == 0


def test_panel_alignment_and_quality(panel):
    assert panel.symbols == SYMBOLS
    assert panel.n_bars == 6 * 1440
    assert panel.quality["clock_gaps"] == 0
    assert not panel.filled.any()
    assert panel.quality["symbols"]["LAGB"]["zero_trade_bars"] > 500
    assert panel.quality["symbols"]["BTC"]["coverage"] == 1.0


def test_missing_bar_is_forward_filled_with_zero_volume(tmp_path, frames):
    """A minute one symbol did not print keeps the previous close and carries no volume."""
    btc = frames["BTC"].head(10)
    alt = frames["LAGA"].head(10).filter(pl.col("open_time") != frames["LAGA"]["open_time"][4])
    root = tmp_path / "s"
    dl._write_month(root / "BTCUSDT", "BTCUSDT", "2024-01", [btc])
    dl._write_month(root / "LAGAUSDT", "LAGAUSDT", "2024-01", [alt])
    panel = dl.load_panel(["BTC", "LAGA"], START, START, store=root)
    assert panel.n_bars == 10
    assert panel.filled[:, 1].tolist() == [False] * 4 + [True] + [False] * 5
    close = panel.get("close", "LAGA")
    assert close[4] == close[3]
    assert panel.get("open", "LAGA")[4] == close[3]
    assert panel.get("trades", "LAGA")[4] == 0 and panel.get("quote_volume", "LAGA")[4] == 0
    assert panel.quality["symbols"]["LAGA"]["missing_bars"] == 1


def test_missing_symbol_is_reported(store):
    with pytest.raises(dl.DataError, match="NOPE"):
        dl.load_panel(["BTC", "NOPE"], START, END, store=store)
    panel = dl.load_panel(["BTC", "NOPE"], START, END, store=store, require=False)
    assert panel.symbols == ["BTC"] and panel.quality["missing_symbols"] == ["NOPE"]


def test_inventory_and_coverage(store):
    rows = {r["symbol"]: r for r in dl.inventory(store=store)}
    assert set(rows) == set(SYMBOLS)
    assert rows["BTC"]["bars"] == 6 * 1440 and rows["BTC"]["months"] == ["2024-01"]
    assert rows["BTC"]["first"] == "2024-01-01 00:00"
    cov = dl.coverage(["BTC", "NOPE"], START, END, store=store)
    assert cov["BTC"]["coverage"] == 1.0 and cov["NOPE"]["coverage"] == 0.0
    assert dl.inventory(store=store / "does-not-exist") == []


# ----------------------------------------------------------------------------- downloads (mocked)
def _month_frame(n: int = 100) -> pl.DataFrame:
    return dl.parse_kline_csv(kline_csv(T0_MS, n, 60_000))


def test_download_uses_monthly_archive_and_then_the_cache(tmp_path, monkeypatch):
    calls = []

    def fake_archive(pair, granularity, stamp):
        calls.append((pair, granularity, stamp))
        return _month_frame(), {"source": granularity, "stamp": stamp, "url": "x", "sha256": "abc",
                                "checksum_verified": True, "rows": 100}

    monkeypatch.setattr(dl, "fetch_archive", fake_archive)
    first = dl.download_symbol("qkc", "2024-03-05", "2024-03-20", store=tmp_path)
    assert first["status"] == "ok" and first["pair"] == "QKCUSDT" and first["symbol"] == "QKC"
    assert calls == [("QKCUSDT", "monthly", "2024-03")]
    assert first["months"][0]["status"] == "downloaded"
    manifest = dl._read_manifest(tmp_path / "QKCUSDT", "QKCUSDT")
    assert manifest["files"]["2024-03"]["complete"] is True
    assert manifest["files"]["2024-03"]["sources"][0]["sha256"] == "abc"

    second = dl.download_symbol("QKC", "2024-03-01", "2024-03-31", store=tmp_path)
    assert len(calls) == 1, "a complete month must not be downloaded twice"
    assert second["months"][0]["status"] == "cached"


def test_download_falls_back_to_daily_archives(tmp_path, monkeypatch):
    seen = []

    def fake_archive(pair, granularity, stamp):
        seen.append((granularity, stamp))
        if granularity == "monthly":
            return None
        day_start = date_to_ms(stamp)
        return dl.parse_kline_csv(kline_csv(day_start, 5, 60_000)), {"source": "daily", "stamp": stamp, "rows": 5}

    monkeypatch.setattr(dl, "fetch_archive", fake_archive)
    monkeypatch.setattr(dl, "fetch_rest", lambda *a, **k: pytest.fail("REST must not be needed"))
    out = dl.download_symbol("ABC", "2024-03-01", "2024-03-03", store=tmp_path)
    assert out["status"] == "ok" and out["rows"] == 15
    assert seen == [("monthly", "2024-03"), ("daily", "2024-03-01"), ("daily", "2024-03-02"), ("daily", "2024-03-03")]
    manifest = dl._read_manifest(tmp_path / "ABCUSDT", "ABCUSDT")
    assert manifest["files"]["2024-03"]["complete"] is False
    assert manifest["files"]["2024-03"]["days"] == ["2024-03-01", "2024-03-02", "2024-03-03"]

    seen.clear()
    again = dl.download_symbol("ABC", "2024-03-02", "2024-03-03", store=tmp_path)
    assert again["months"][0]["status"] == "cached" and seen == []


def test_download_of_unknown_symbol_is_missing_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "fetch_archive", lambda *a, **k: None)
    monkeypatch.setattr(dl, "fetch_rest", lambda *a, **k: None)
    out = dl.download_symbol("NOPE", "2024-03-01", "2024-03-31", store=tmp_path)
    assert out["status"] == "missing" and out["rows"] == 0
    assert len(out["missing_days"]) == 31


def test_download_batch_survives_one_failing_symbol(tmp_path, monkeypatch):
    def fake(symbol, start, end, **kwargs):
        if symbol == "BAD":
            raise dl.DataError("boom")
        return {"symbol": symbol, "pair": symbol + "USDT", "months": [], "rows": 1, "missing_days": [], "status": "ok"}

    monkeypatch.setattr(dl, "download_symbol", fake)
    out = dl.download(["GOOD", "BAD"], "2024-03-01", "2024-03-02", store=tmp_path)
    assert [o["status"] for o in out] == ["ok", "error"] and "boom" in out[1]["error"]


class _Resp:
    def __init__(self, content: bytes):
        self.content = content
        self.text = content.decode("utf-8", "ignore")


def _zip(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("X-1m-2024-03.csv", raw)
    return buf.getvalue()


def test_fetch_archive_verifies_the_published_checksum(monkeypatch):
    payload = _zip(kline_csv(T0_MS, 3, 60_000))
    good = f"{sha256_bytes(payload)}  X-1m-2024-03.zip\n".encode()

    def http(url, **kwargs):
        return _Resp(good if url.endswith(".CHECKSUM") else payload)

    monkeypatch.setattr(dl, "_http_get", http)
    df, meta = dl.fetch_archive("XUSDT", "monthly", "2024-03")
    assert df.height == 3 and meta["checksum_verified"] is True and meta["sha256"] == sha256_bytes(payload)

    monkeypatch.setattr(dl, "_http_get",
                        lambda url, **k: _Resp(b"deadbeef  x.zip\n" if url.endswith(".CHECKSUM") else payload))
    with pytest.raises(dl.DataError, match="checksum"):
        dl.fetch_archive("XUSDT", "monthly", "2024-03")

    monkeypatch.setattr(dl, "_http_get", lambda url, **k: None)
    assert dl.fetch_archive("XUSDT", "monthly", "2024-03") is None


def test_import_csv_from_the_download_tab(tmp_path):
    csv_path = tmp_path / "BTC-USDT_1m_2026-02-11_to_2026-02-12.csv"
    start = date_to_ms("2026-02-11")
    rows = ["timestamp,datetime,open,high,low,close,volume,quote_volume,trades"]
    for i in range(1500):
        rows.append(f"{start + i * MS_PER_MINUTE},x,1,2,0.5,1.5,10,15,7")
    csv_path.write_text("\n".join(rows), encoding="utf-8")
    out = dl.import_csv(csv_path, store=tmp_path / "store")
    assert out["pair"] == "BTCUSDT" and out["rows"] == 1500
    df = dl.load_klines("BTC", "2026-02-11", "2026-02-12", store=tmp_path / "store")
    assert df.height == 1500 and df["close"][0] == 1.5
    manifest = dl._read_manifest(tmp_path / "store" / "BTCUSDT", "BTCUSDT")
    assert manifest["files"]["2026-02"]["days"] == ["2026-02-11"]  # only the complete day counts as covered

    bad = tmp_path / "BTC-USDT_5m_2026-02-11_to_2026-02-12.csv"
    bad.write_text(rows[0], encoding="utf-8")
    with pytest.raises(dl.DataError):
        dl.import_csv(bad, store=tmp_path / "store")
