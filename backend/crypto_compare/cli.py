"""Command line interface.

Run from the ``backend`` folder::

    python -m crypto_compare regimes
    python -m crypto_compare download-data --regime bull
    python -m crypto_compare analyze-stats --regime bull
    python -m crypto_compare train --regimes bull crash
    python -m crypto_compare simulate --symbol QKC --regime bull --params entry=0.0 hold=-0.0001
    python -m crypto_compare walk-forward --start 2024-02-25 --end 2024-05-01
    python -m crypto_compare report --run <run id>
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__
from .config import all_symbols, custom_regime, get_regime, load_config
from .utils import data_dir, read_json, reports_dir, write_json


def _say(message: str = "") -> None:
    print(message, flush=True)


def _table(headers: list[str], rows: list[list[Any]]) -> None:
    cells = [[str(c) for c in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h) for i, h in enumerate(headers)]
    _say("  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    _say("  ".join("-" * w for w in widths))
    for row in cells:
        _say("  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(row, widths))))


def _pct(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{value * 100:+.{digits}f}%"


def _config(args: argparse.Namespace) -> dict:
    overrides: dict[str, Any] = {}
    if getattr(args, "no_controls", False):
        overrides["controls"] = []
    if getattr(args, "selection", None):
        overrides.setdefault("selection", {})["mode"] = args.selection
    if getattr(args, "features", None):
        overrides.setdefault("model", {})["feature_set"] = args.features
    if getattr(args, "fee", None) is not None:
        overrides["fee_rate"] = args.fee
    return load_config(getattr(args, "config", None), overrides)


def _resolve_regime(cfg: dict, args: argparse.Namespace) -> dict:
    if getattr(args, "regime", None):
        return get_regime(cfg, args.regime)
    if getattr(args, "start", None) and getattr(args, "end", None):
        return custom_regime(f"{args.start}_{args.end}", args.start, args.end)
    raise SystemExit("choose --regime NAME or --start YYYY-MM-DD --end YYYY-MM-DD")


def _ensure_data(cfg: dict, regimes: list[dict], symbols: list[str] | None = None) -> None:
    from .data_loader import download

    for regime in regimes:
        _say(f"checking data for {regime['name']} ({regime['start']} to {regime['end']})")
        for item in download(symbols or all_symbols(cfg), regime["start"], regime["end"], log=_say):
            if item["status"] != "ok":
                _say(f"  {item['symbol']}: {item['status']} {item.get('error', '')}")


# --------------------------------------------------------------------------- commands
def cmd_regimes(args: argparse.Namespace) -> int:
    from .data_loader import coverage

    cfg = _config(args)
    rows = []
    for name in cfg["regimes"]:
        regime = get_regime(cfg, name)
        cov = coverage(all_symbols(cfg), regime["start"], regime["end"])
        ready = sum(1 for c in cov.values() if c["coverage"] >= 0.99)
        paper = (cfg.get("paper_reference", {}).get("thresholds") or {}).get(name)
        rows.append([name, regime["label"], regime["start"], regime["end"], f"{ready}/{len(cov)}",
                     f"{paper[0]:+.4f} / {paper[1]:+.4f}" if paper else "-"])
    _table(["regime", "label", "start", "end", "symbols ready", "paper thresholds"], rows)
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    from .data_loader import download

    cfg = _config(args)
    if args.all_regimes:
        spans = [get_regime(cfg, n) for n in cfg["regimes"]]
    elif args.regime:
        spans = [get_regime(cfg, n) for n in args.regime]
    elif args.start and args.end:
        spans = [custom_regime("custom", args.start, args.end)]
    else:
        raise SystemExit("choose --regime NAME..., --all-regimes, or --start / --end")
    symbols = args.symbols or all_symbols(cfg)
    failed = 0
    for span in spans:
        _say(f"== {span['name']}: {span['start']} to {span['end']} ==")
        results = download(symbols, span["start"], span["end"], force=args.force, log=_say)
        _table(["symbol", "status", "bars stored", "missing days"],
               [[r["symbol"], r["status"], f"{r['rows']:,}", len(r["missing_days"])] for r in results])
        failed += sum(r["status"] in ("missing", "error") for r in results)
    return 1 if failed else 0


def cmd_import_csv(args: argparse.Namespace) -> int:
    from .data_loader import DataError, import_csv

    paths = [Path(p) for p in args.files] or sorted(data_dir().glob("*_1m_*.csv"))
    if not paths:
        _say(f"no 1m CSV files found in {data_dir()}")
        return 1
    for path in paths:
        try:
            result = import_csv(path)
            _say(f"{path.name}: {result['rows']:,} bars -> {result['pair']}")
        except DataError as exc:
            _say(f"{path.name}: skipped ({exc})")
    return 0


def cmd_inventory(args: argparse.Namespace) -> int:
    from .data_loader import inventory

    rows = inventory()
    if not rows:
        _say("the data store is empty; run download-data first")
        return 0
    _table(["symbol", "bars", "first bar (UTC)", "last bar (UTC)", "months", "trades"],
           [[r["symbol"], f"{r['bars']:,}", r["first"], r["last"], len(r["months"]), f"{r['trades']:,}"] for r in rows])
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    from .data_loader import load_panel
    from .report import write_stats_files
    from .stats_analysis import analyze

    cfg = _config(args)
    regime = _resolve_regime(cfg, args)
    symbols = [cfg["leader"]] + [s for s in (args.symbols or all_symbols(cfg)[1:])]
    if args.download:
        _ensure_data(cfg, [regime], symbols)
    panel = load_panel(symbols, regime["start"], regime["end"])
    stats = analyze(panel, cfg["leader"], symbols[1:], with_var=not args.no_var, n_boot=args.boot,
                    seed=cfg["model"]["seed"])
    stats["regime"] = {"name": regime["name"], "start": str(regime["start"]), "end": str(regime["end"])}

    _say(f"Cross-correlation with {cfg['leader']} ({regime['name']}, {panel.n_bars:,} bars). "
         f"Negative lag = {cfg['leader']} leads.")
    lags = stats["lags"]
    _table(["symbol"] + [f"{k:+d}" for k in lags] + ["ISI", "peak"],
           [[s] + [f"{v:+.3f}" for v in stats["xcorr"][s]] + [f"{stats['isi'][s]:+.3f}", f"{stats['peak_lag'][s]:+d}"]
            for s in stats["symbols"]])
    _say()
    _say("Granger causality (1-minute lag), first-order autocorrelation and estimated half-spread")
    _table(["symbol", f"F {cfg['leader']}->alt", "p", f"F alt->{cfg['leader']}", "p", "autocorr", "half-spread bps",
            "no-trade bars"],
           [[s, f"{stats['granger'][s]['leader_to_alt']['f']:.1f}", f"{stats['granger'][s]['leader_to_alt']['p']:.2e}",
             f"{stats['granger'][s]['alt_to_leader']['f']:.2f}", f"{stats['granger'][s]['alt_to_leader']['p']:.3f}",
             f"{stats['autocorr1'][s]:+.3f}", f"{stats['roll_half_spread_bps'][s]:.1f}",
             f"{stats['zero_trade_pct'][s]:.1f}%"] for s in stats["symbols"]])
    test = stats["liquidity_test"]
    if test.get("r") is not None:
        _say()
        _say(f"H2 (liquidity vs responsiveness): r = {test['r']:.3f}, t = {test['t']:.2f}, "
             f"one-sided p = {test['p']:.4f}, n = {test['n']} coins")
    _say()
    for finding in stats["findings"]:
        _say(f"- {finding['description']}")
    out_dir = Path(args.out) if args.out else reports_dir() / f"stats-{regime['name']}"
    write_stats_files(stats, out_dir)
    _say(f"\nfiles written to {out_dir}")
    return 0


def _print_run(results: dict) -> None:
    for name, res in (results.get("regimes") or {}).items():
        base = res["baseline"]
        paper = (res.get("paper") or {})
        paper_thr, paper_ret = paper.get("thresholds"), paper.get("returns_pct") or {}
        _say(f"\n== {res['regime']['label']} ({res['regime']['start']} to {res['regime']['end']}) ==")
        _say(f"thresholds: entry {base['best']['entry']:+.4f}, hold {base['best']['hold']:+.4f}"
             + (f"   (paper: {paper_thr[0]:+.4f}, {paper_thr[1]:+.4f})" if paper_thr else ""))
        rows = []
        for sym, c in base["coins"].items():
            ref = paper_ret.get(sym) or {}
            rows.append([sym, c["group"], _pct(c["bh"]["total_return"]), _pct(c["lag"]["total_return"]),
                         f"{ref['bh']:+d}%" if "bh" in ref else "-", f"{ref['lag']:+d}%" if "lag" in ref else "-",
                         c["lag"]["n_trades"], f"{c['lag']['sharpe']:.1f}", _pct(-c["lag"]["max_drawdown"])])
        _table(["coin", "group", "buy&hold", "lag", "paper b&h", "paper lag", "trades", "sharpe", "max dd"], rows)
        if base.get("execution"):
            _say("\nexecution scenarios (mean out-of-sample return, small caps)")
            _table(["scenario", "same thresholds", "re-optimised", "trades"],
                   [[s["name"], _pct(s["same_thresholds"]["mean_return"]), _pct(s["reoptimized"]["mean_return"]),
                     sum(s["reoptimized"]["trades"].values())] for s in base["execution"]])
        if base.get("exits"):
            _say("\nexit rules (mean out-of-sample return, small caps)")
            _table(["exit", "paper fills", "realistic fills", "trades/coin"],
                   [[e["name"], _pct(e["paper"]["mean_return"]), _pct((e.get("realistic") or {}).get("mean_return")),
                     f"{e['paper']['mean_trades']:.0f}"] for e in base["exits"]])
        controls = {k: v for k, v in (res.get("controls") or {}).items() if "skipped" not in v}
        if controls:
            _say("\ncontrols (mean return, small caps)")
            _table(["variant", "in-sample", "out-of-sample"],
                   [["baseline", _pct(base["mean_is_return"]), _pct(base["mean_oos_return"])]]
                   + [[k, _pct(v["mean_is_return"]), _pct(v["mean_oos_return"])] for k, v in controls.items()])
        dsr, pbo = base["dsr"].get("dsr"), base["pbo"].get("pbo")
        _say(f"\nDSR {dsr:.3f}" if dsr is not None else "\nDSR -", )
        _say(f"PBO {pbo:.0%}" if pbo is not None else "PBO -")
        assess = res.get("assessment") or {}
        if assess:
            _say(f"verdict: {assess['headline']}")
            for point in assess["points"]:
                _say(f"  - {point['text']}")
    wf = results.get("walk_forward")
    if wf:
        _say(f"\n== walk-forward {wf['start']} to {wf['end']} ==")
        _table(["fold", "test from", "entry", "hold", "in-sample", "paper fills", "realistic fills", "buy&hold"],
               [[f["index"], f["oos_start"], f"{f['best']['entry']:+.4f}", f"{f['best']['hold']:+.4f}",
                 _pct(f["mean_is_return"]), _pct(f["mean_oos_return"]), _pct(f.get("mean_realistic_return")),
                 _pct(f["mean_bh_return"])] for f in wf["folds"]])
        _say(f"stitched: lag {_pct(wf['mean_oos_return'])} with paper fills, "
             f"{_pct(wf.get('mean_realistic_return'))} with realistic fills, "
             f"buy-and-hold {_pct(wf['mean_bh_return'])}; "
             f"{wf['positive_folds']}/{len(wf['folds'])} folds positive; DSR {wf['dsr'].get('dsr')}; "
             f"PBO {wf['pbo'].get('pbo')}")
        assess = wf.get("assessment") or {}
        if assess:
            _say(f"verdict: {assess['headline']}")
            for point in assess["points"]:
                _say(f"  - {point['text']}")


def _progress_printer():
    state = {"last": 0.0}

    def progress(fraction: float, phase: str, detail: str) -> None:
        now = time.monotonic()
        if now - state["last"] >= 2.0 or fraction >= 1.0:
            state["last"] = now
            _say(f"  [{fraction * 100:5.1f}%] {phase}: {detail}")

    return progress


def cmd_train(args: argparse.Namespace) -> int:
    from .backtest import run_experiment

    cfg = _config(args)
    names = list(cfg["regimes"]) if args.all_regimes else (args.regimes or ["bull"])
    if args.download:
        _ensure_data(cfg, [get_regime(cfg, n) for n in names])
    results = run_experiment(cfg, names, run_id=args.run_id, log=_say, progress=_progress_printer())
    _print_run(results)
    _say(f"\nreport: {reports_dir() / results['run_id'] / 'report.html'}")
    return 0


def cmd_walk_forward(args: argparse.Namespace) -> int:
    from .backtest import run_walk_forward

    cfg = _config(args)
    if args.download:
        _ensure_data(cfg, [custom_regime("walk-forward", args.start, args.end)])
    results = run_walk_forward(cfg, args.start, args.end, run_id=args.run_id, log=_say, progress=_progress_printer())
    _print_run(results)
    _say(f"\nreport: {reports_dir() / results['run_id'] / 'report.html'}")
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    from .backtest import simulate_single

    cfg = _config(args)
    params = dict(item.split("=", 1) for item in args.params)
    if "entry" not in params or "hold" not in params:
        raise SystemExit("--params needs entry=<threshold> hold=<threshold>")
    regime = _resolve_regime(cfg, args)
    if args.download:
        _ensure_data(cfg, [regime], [cfg["leader"], args.symbol])
    out = simulate_single(cfg, regime, args.symbol.upper(), float(params["entry"]), float(params["hold"]),
                          args.execution)
    _say(f"{out['symbol']} in {out['regime']}: entry {out['entry']:+.4f}, hold {out['hold']:+.4f}, "
         f"execution {out['execution']}")
    rows = []
    for label in ("in_sample", "out_of_sample"):
        lag, bh = out[label]["lag"], out[label]["bh"]
        rows.append([label.replace("_", "-"), _pct(bh["total_return"]), _pct(lag["total_return"]), lag["n_trades"],
                     "-" if lag["hit_rate"] is None else f"{lag['hit_rate']:.0%}", f"{lag['sharpe']:.1f}",
                     _pct(-lag["max_drawdown"])])
    _table(["window", "buy&hold", "lag", "trades", "winning", "sharpe", "max dd"], rows)
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from .backtest import benchmark

    cfg = _config(args)
    out = benchmark(cfg, get_regime(cfg, args.regime), args.n)
    for key, value in out.items():
        _say(f"{key:>24}: {value}")
    path = reports_dir() / "benchmark.json"
    write_json(path, out)
    _say(f"\nsaved to {path}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from .report import write_reports

    run_dir = reports_dir() / args.run
    path = run_dir / "results.json"
    if not path.exists():
        _say(f"no results.json in {run_dir}")
        return 1
    results = read_json(path)
    results["files"] = write_reports(results, run_dir)
    write_json(path, results)
    _say(f"report rebuilt: {run_dir / 'report.html'}")
    return 0


def cmd_runs(args: argparse.Namespace) -> int:
    root = reports_dir()
    rows = []
    for path in sorted(root.glob("*/results.json"), reverse=True):
        try:
            res = read_json(path)
        except Exception:
            continue
        scope = ", ".join(res.get("regimes") or {}) or res.get("mode", "")
        rows.append([res["run_id"], res.get("mode", ""), scope, res.get("elapsed_seconds", "")])
    if not rows:
        _say(f"no runs in {root}")
        return 0
    _table(["run id", "mode", "scope", "seconds"], rows)
    return 0


# --------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crypto_compare",
        description="Backtesting engine for lagged BTC -> altcoin price transmission (research only).")
    parser.add_argument("--version", action="version", version=f"crypto_compare {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", help="YAML file with overrides for config/default.yaml")

    p = sub.add_parser("regimes", help="list the market regimes and whether their data is stored")
    common(p)
    p.set_defaults(func=cmd_regimes)

    p = sub.add_parser("download-data", help="download 1-minute klines from the Binance public data repository")
    common(p)
    p.add_argument("--symbols", nargs="+", help="base assets or pairs, e.g. BTC QKCUSDT (default: config universe)")
    p.add_argument("--regime", nargs="+", help="regime name(s) from the config")
    p.add_argument("--all-regimes", action="store_true")
    p.add_argument("--start", help="YYYY-MM-DD")
    p.add_argument("--end", help="YYYY-MM-DD")
    p.add_argument("--force", action="store_true", help="re-download even if already stored")
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("import-csv", help="add CSV files saved by the web app's Data Download tab to the store")
    p.add_argument("files", nargs="*")
    p.set_defaults(func=cmd_import_csv)

    p = sub.add_parser("inventory", help="show what is in the data store")
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("analyze-stats", help="cross-correlation, ISI, Granger causality, VAR impulse responses")
    common(p)
    p.add_argument("--regime")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--no-var", action="store_true", help="skip the VAR / impulse-response step")
    p.add_argument("--boot", type=int, default=100, help="bootstrap replications for the impulse-response bands")
    p.add_argument("--out", help="output folder (default reports/stats-<regime>)")
    p.add_argument("--download", action="store_true", help="fetch missing data first")
    p.set_defaults(func=cmd_analyze)

    def run_options(p: argparse.ArgumentParser) -> None:
        common(p)
        p.add_argument("--selection", choices=["in_sample", "validation"], help="how thresholds are picked")
        p.add_argument("--features", choices=["paper", "extended"])
        p.add_argument("--fee", type=float, help="fee per trade as a fraction, e.g. 0.0002")
        p.add_argument("--run-id", help="name of the run; reuse an id to resume an interrupted run")
        p.add_argument("--download", action="store_true", help="fetch missing data first")

    p = sub.add_parser("train", help="in-sample threshold search + out-of-sample backtest + report")
    run_options(p)
    p.add_argument("--regimes", nargs="+")
    p.add_argument("--all-regimes", action="store_true")
    p.add_argument("--no-controls", action="store_true", help="skip the negative / alternative controls")
    p.set_defaults(func=cmd_train)

    p = sub.add_parser("walk-forward", help="rolling train / test folds over a date range")
    run_options(p)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.set_defaults(func=cmd_walk_forward)

    p = sub.add_parser("simulate", help="one coin and one threshold pair")
    common(p)
    p.add_argument("--symbol", required=True)
    p.add_argument("--regime")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--params", nargs="+", required=True, metavar="NAME=VALUE", help="entry=0.0 hold=-0.0001")
    p.add_argument("--execution", default="paper_close", help="name of an execution scenario from the config")
    p.add_argument("--download", action="store_true")
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("benchmark", help="time training and simulation")
    common(p)
    p.add_argument("--regime", default="bull")
    p.add_argument("-n", type=int, default=100, help="approximate number of threshold pairs")
    p.set_defaults(func=cmd_benchmark)

    p = sub.add_parser("report", help="rebuild report.html and the CSV tables of a finished run")
    p.add_argument("--run", required=True)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("runs", help="list finished runs")
    p.set_defaults(func=cmd_runs)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:  # Windows consoles default to a legacy code page
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        _say("interrupted")
        return 130
    except Exception as exc:
        from .data_loader import DataError

        if isinstance(exc, (DataError, KeyError, ValueError, FileNotFoundError)):
            _say(f"error: {exc}")
            return 2
        raise


if __name__ == "__main__":
    raise SystemExit(main())
