"""Command line interface, driven in-process against the synthetic store."""
from __future__ import annotations

import pytest

from crypto_compare import data_loader as dl
from crypto_compare.cli import build_parser, main


def run(capsys, *argv):
    code = main([str(a) for a in argv])
    return code, capsys.readouterr().out


def test_regimes_lists_data_readiness(workspace, config_file, capsys):
    code, out = run(capsys, "regimes", "--config", config_file)
    assert code == 0
    line = next(l for l in out.splitlines() if l.startswith("test"))
    assert "4/4" in line and "2024-01-01" in line
    assert "0/4" in next(l for l in out.splitlines() if l.startswith("bull "))


def test_inventory(workspace, capsys):
    code, out = run(capsys, "inventory")
    assert code == 0 and "BTC" in out and "8,640" in out and "2024-01-01 00:00" in out


def test_inventory_of_an_empty_store(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CC_DATA_DIR", str(tmp_path))
    code, out = run(capsys, "inventory")
    assert code == 0 and "empty" in out


def test_analyze_stats(workspace, config_file, capsys):
    code, out = run(capsys, "analyze-stats", "--regime", "test", "--config", config_file, "--boot", 5)
    assert code == 0
    assert "Cross-correlation with BTC" in out and "LAGA follows BTC with a delay" in out
    assert "SYNC moves with BTC in the same minute" in out
    stats_dir = workspace / "reports" / "stats-test"
    assert {p.name for p in stats_dir.iterdir()} == {"cross_correlation.csv", "granger.csv", "stats.json"}


def test_train_report_and_runs(workspace, config_file, capsys):
    code, out = run(capsys, "train", "--regimes", "test", "--no-controls", "--run-id", "cli-run",
                    "--config", config_file)
    assert code == 0
    assert "thresholds: entry" in out and "LAGA" in out and "verdict:" in out and "report:" in out
    run_dir = workspace / "reports" / "cli-run"
    assert (run_dir / "report.html").exists() and (run_dir / "results.json").exists()

    code, out = run(capsys, "runs")
    assert code == 0 and "cli-run" in out and "regimes" in out

    (run_dir / "report.html").unlink()
    code, out = run(capsys, "report", "--run", "cli-run")
    assert code == 0 and (run_dir / "report.html").exists()

    code, out = run(capsys, "report", "--run", "does-not-exist")
    assert code == 1 and "no results.json" in out


def test_simulate(workspace, config_file, capsys):
    code, out = run(capsys, "simulate", "--symbol", "laga", "--regime", "test", "--params", "entry=0.0",
                    "hold=-0.0001", "--config", config_file)
    assert code == 0 and "LAGA in test" in out and "out-of-sample" in out and "in-sample" in out
    with pytest.raises(SystemExit):
        main(["simulate", "--symbol", "LAGA", "--regime", "test", "--params", "entry=0.0", "--config", str(config_file)])


def test_walk_forward_and_benchmark(workspace, config_file, capsys):
    code, out = run(capsys, "walk-forward", "--start", "2024-01-01", "--end", "2024-01-06", "--run-id", "wf",
                    "--config", config_file)
    assert code == 0 and "walk-forward 2024-01-01 to 2024-01-06" in out and "folds positive" in out
    code, out = run(capsys, "benchmark", "--regime", "test", "-n", 9, "--config", config_file)
    assert code == 0 and "simulations_per_second" in out and (workspace / "reports" / "benchmark.json").exists()


def test_errors_are_reported_without_a_traceback(workspace, config_file, capsys):
    code, out = run(capsys, "train", "--regimes", "nope", "--config", config_file)
    assert code == 2 and "error:" in out and "unknown regime" in out
    code, out = run(capsys, "analyze-stats", "--start", "2023-01-01", "--end", "2023-01-05", "--config", config_file)
    assert code == 2 and "download it first" in out
    code, out = run(capsys, "runs")
    assert code == 0


def test_download_data_uses_the_loader(workspace, config_file, capsys, monkeypatch):
    seen = []

    def fake_download(symbols, start, end, **kwargs):
        seen.append((list(symbols), str(start), str(end), kwargs.get("force")))
        return [{"symbol": s, "pair": s + "USDT", "months": [], "rows": 10, "missing_days": [],
                 "status": "missing" if s == "ZZZ" else "ok"} for s in symbols]

    monkeypatch.setattr(dl, "download", fake_download)
    code, out = run(capsys, "download-data", "--regime", "test", "--config", config_file)
    assert code == 0 and seen[-1] == (["BTC", "LAGA", "LAGB", "SYNC"], "2024-01-01", "2024-01-06", False)
    code, out = run(capsys, "download-data", "--symbols", "BTC", "ZZZ", "--start", "2024-03-01", "--end",
                    "2024-03-02", "--force")
    assert code == 1 and seen[-1] == (["BTC", "ZZZ"], "2024-03-01", "2024-03-02", True) and "missing" in out
    with pytest.raises(SystemExit):
        main(["download-data"])


def test_import_csv(workspace, capsys):
    code, out = run(capsys, "import-csv")
    assert code == 1 and "no 1m CSV files" in out
    path = workspace / "data" / "ETH-USDT_1m_2026-02-11_to_2026-02-11.csv"
    path.write_text("timestamp,datetime,open,high,low,close,volume,quote_volume,trades\n"
                    "1770768000000,x,1,2,0.5,1.5,10,15,7\n", encoding="utf-8")
    code, out = run(capsys, "import-csv")
    assert code == 0 and "1 bars -> ETHUSDT" in out
    assert dl.load_klines("ETH", "2026-02-11", "2026-02-11").height == 1


def test_parser_requires_a_command():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])
