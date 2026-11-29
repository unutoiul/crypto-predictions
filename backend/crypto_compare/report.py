"""Reports: CSV tables and a self-contained HTML page for a run.

The HTML needs no network access: charts are inline SVG / CSS drawn here, with a few
lines of inline JavaScript that add a crosshair tooltip to the line charts. Colours come
from one validated palette (light and dark steps) defined once as CSS variables.
"""
from __future__ import annotations

import csv
import html
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .utils import write_json

# Fixed colour slot per coin so a coin keeps its colour in every chart of a run.
MAX_SERIES = 7
BLUE_STEPS = ["#cce3fd", "#9dc8f7", "#6aabf1", "#257de0", "#1b64be", "#0e3d7e"]
BLUE_STEPS_DARK = ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#b6d5f8"]
XCORR_EDGES = [0.02, 0.05, 0.1, 0.2, 0.4, 0.7]     # absolute correlation
SHARE_EDGES = [0.02, 0.1, 0.25, 0.5, 0.75, 0.9]    # share of the largest absolute value


def _mix(a: str, b: str, t: float) -> str:
    pa = [int(a[i: i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i: i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


RED_STEPS = [_mix("#efefef", "#c02c2d", t) for t in (0.18, 0.34, 0.5, 0.68, 0.84, 1.0)]
RED_STEPS_DARK = [_mix("#383838", "#eb6263", t) for t in (0.2, 0.36, 0.52, 0.68, 0.84, 1.0)]


# --------------------------------------------------------------------------- formatting
def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def pct(value: float | None, digits: int = 1, signed: bool = True) -> str:
    if value is None or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "-"
    return f"{value * 100:{'+' if signed else ''},.{digits}f}%"


def num(value: float | None, digits: int = 2) -> str:
    if value is None or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "-"
    return f"{value:,.{digits}f}"


def thr(value: float | None) -> str:
    return "-" if value is None else f"{value:+.4f}"


def sign_class(value: float | None) -> str:
    if value is None or not math.isfinite(value) or value == 0:
        return ""
    return "up" if value > 0 else "down"


def _bin(value: float, edges: list[float]) -> int:
    """0 for |value| below the first edge, else 1..len(edges)."""
    magnitude = abs(value)
    return sum(1 for e in edges if magnitude >= e)


def heat_class(value: float | None, edges: list[float], scale: float = 1.0) -> str:
    if value is None or not math.isfinite(value) or scale <= 0:
        return "h0"
    level = min(_bin(value / scale, edges), 6)
    if level == 0:
        return "h0"
    return f"{'p' if value > 0 else 'n'}{level}"


def _nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    span = (hi - lo) or 1.0
    raw = span / target
    magnitude = 10 ** math.floor(math.log10(raw))
    step = magnitude
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * magnitude
        if span / step <= target:
            break
    tick = math.ceil(lo / step) * step
    out = []
    while tick <= hi + step * 1e-9:
        out.append(round(tick, 10))
        tick += step
    return out


def _date_label(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%b %d")


def coin_slots(symbols: list[str]) -> dict[str, str]:
    """Colour class per coin, in fixed universe order (never by rank)."""
    return {sym: f"s{i + 1}" for i, sym in enumerate(symbols[:MAX_SERIES])}


# --------------------------------------------------------------------------- charts
def line_chart(ts: list[float], series: list[dict[str, Any]], *, unit: str = "%", height: int = 280,
               label_ends: bool = False, aria: str = "") -> str:
    """Multi-line chart. ``series`` items: ``{name, values, cls}``; ``cls`` is a colour class."""
    series = [s for s in series if s.get("values")]
    if not series or not ts:
        return '<p class="muted">No data.</p>'
    width = 760
    left, right, top, bottom = 52, (132 if label_ends else 18), 12, 28
    plot_w, plot_h = width - left - right, height - top - bottom
    n = len(ts)
    lo = min(0.0, min(min(s["values"]) for s in series))
    hi = max(0.0, max(max(s["values"]) for s in series))
    ticks = _nice_ticks(lo, hi)
    lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
    span = (hi - lo) or 1.0

    def x(i: int) -> float:
        return left + (plot_w * i / (n - 1) if n > 1 else 0)

    def y(v: float) -> float:
        return top + plot_h * (1 - (v - lo) / span)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria)}" tabindex="0">']
    for tick in ticks:
        cls = "axis" if tick == 0 else "grid"
        parts.append(f'<line class="{cls}" x1="{left}" x2="{left + plot_w}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>')
        parts.append(f'<text class="tick" x="{left - 8}" y="{y(tick) + 4:.1f}" text-anchor="end">'
                     f'{tick:,.0f}{esc(unit)}</text>')
    for k in range(6):
        i = round((n - 1) * k / 5)
        anchor = "start" if k == 0 else "end" if k == 5 else "middle"
        parts.append(f'<text class="tick" x="{x(i):.1f}" y="{height - 8}" text-anchor="{anchor}">'
                     f'{_date_label(ts[i])}</text>')
    for s in series:
        points = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(s["values"]))
        parts.append(f'<polyline class="line {esc(s["cls"])}" points="{points}"/>')
    labelled: list[float] = []
    for s in series:
        end_y = y(s["values"][-1])
        parts.append(f'<circle class="dot {esc(s["cls"])}" cx="{x(n - 1):.1f}" cy="{end_y:.1f}" r="4"/>')
        if label_ends and all(abs(end_y - other) >= 15 for other in labelled):
            labelled.append(end_y)
            parts.append(f'<text class="endlabel" x="{x(n - 1) + 10:.1f}" y="{end_y + 4:.1f}">'
                         f'<tspan class="strong">{s["values"][-1]:+,.1f}{esc(unit)}</tspan> {esc(s["name"])}</text>')
    parts.append("</svg>")

    legend = ""
    if len(series) > 1:
        legend = '<div class="legend">' + "".join(
            f'<span class="key"><i class="swatch {esc(s["cls"])}"></i>{esc(s["name"])}</span>' for s in series
        ) + "</div>"
    payload = {
        "ts": ts, "unit": unit, "geom": {"left": left, "top": top, "w": plot_w, "h": plot_h, "width": width},
        "series": [{"name": s["name"], "cls": s["cls"], "values": s["values"]} for s in series],
    }
    return (f'<div class="chart linechart" data-chart="{esc(json.dumps(payload))}">{legend}'
            f'{"".join(parts)}<div class="tip" hidden></div></div>')


def bar_chart(rows: list[dict[str, Any]], *, aria: str = "") -> str:
    """Horizontal bars from a zero baseline. Row: ``{label, value, cls?, note?}`` (value is a fraction)."""
    rows = [r for r in rows if r.get("value") is not None and math.isfinite(r["value"])]
    if not rows:
        return '<p class="muted">No data.</p>'
    lo = min(0.0, min(r["value"] for r in rows))
    hi = max(0.0, max(r["value"] for r in rows))
    span = (hi - lo) or 1.0
    zero = (0 - lo) / span * 100
    out = [f'<div class="bars" role="img" aria-label="{esc(aria)}">']
    for r in rows:
        value = r["value"]
        width = abs(value) / span * 100
        cls = r.get("cls") or ("pos" if value >= 0 else "neg")
        if value >= 0:
            bar = f'<span class="bar {cls} right" style="left:{zero:.2f}%;width:{width:.2f}%"></span>'
            label = f'<span class="barval" style="left:calc({zero + width:.2f}% + 6px)">{pct(value)}</span>'
        else:
            bar = f'<span class="bar {cls} left" style="left:{zero - width:.2f}%;width:{width:.2f}%"></span>'
            label = f'<span class="barval" style="right:calc({100 - zero + width:.2f}% + 6px)">{pct(value)}</span>'
        note = f' <span class="muted">{esc(r["note"])}</span>' if r.get("note") else ""
        out.append(
            f'<div class="barrow" title="{esc(r["label"])}: {pct(value)}">'
            f'<div class="barlabel">{esc(r["label"])}{note}</div>'
            f'<div class="track"><div class="inner"><span class="zero" style="left:{zero:.2f}%"></span>'
            f'{bar}{label}</div></div></div>')
    out.append("</div>")
    return "".join(out)


def heat_legend(edges: list[float], *, as_share: bool = False) -> str:
    def text(e: float) -> str:
        return f"{e:.0%}" if as_share else f"{e:g}"

    cells = ['<span class="hcell h0"></span><span class="muted">below ' + text(edges[0]) + "</span>"]
    for i, e in enumerate(edges, start=1):
        cells.append(f'<span class="hcell p{i}"></span><span class="muted">{text(e)}+</span>')
    note = " of the largest value" if as_share else ""
    return ('<div class="legend heat">' + "".join(cells)
            + f'<span class="hcell n3"></span><span class="muted">negative{note}</span></div>')


def grid_table(table: list[dict], best: dict | None, key: str = "mean_return") -> str:
    """Entry x hold threshold grid; colour = share of the largest absolute value."""
    entries = sorted({r["entry"] for r in table})
    holds = sorted({r["hold"] for r in table})
    lookup = {(r["entry"], r["hold"]): r[key] for r in table}
    scale = max((abs(v) for v in lookup.values()), default=0.0)
    out = ['<table class="heatmap"><thead><tr><th>entry \\ hold</th>'
           + "".join(f"<th>{thr(h)}</th>" for h in holds) + "</tr></thead><tbody>"]
    for e in entries:
        out.append(f"<tr><th>{thr(e)}</th>")
        for h in holds:
            v = lookup.get((e, h))
            chosen = best is not None and e == best["entry"] and h == best["hold"]
            out.append(f'<td class="{heat_class(v, SHARE_EDGES, scale)}{" chosen" if chosen else ""}" '
                       f'title="entry {thr(e)}, hold {thr(h)}: {pct(v)}">{pct(v, 0)}'
                       f'{"<small>selected</small>" if chosen else ""}</td>')
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def tile(label: str, value: str, note: str = "", tone: str = "") -> str:
    return (f'<div class="tile {tone}"><div class="tlabel">{esc(label)}</div>'
            f'<div class="tvalue">{esc(value)}</div><div class="tnote">{esc(note)}</div></div>')


def _table(headers: list[str], rows: list[list[str]], numeric_from: int = 1) -> str:
    head = "".join(f'<th class="{"num" if i >= numeric_from else ""}">{h}</th>' for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(f'<td class="{"num" if i >= numeric_from else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>"
        for r in rows)
    return f'<div class="tablewrap"><table class="data"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _delta(value: float | None, digits: int = 1) -> str:
    return f'<span class="{sign_class(value)}">{pct(value, digits)}</span>'


# --------------------------------------------------------------------------- HTML sections
STATUS_TEXT = {"survives": ("good", "Survives"), "paper_only": ("warn", "Paper-only"), "no_edge": ("bad", "No edge")}


def _regime_section(name: str, res: dict, cfg: dict) -> str:
    base = res["baseline"]
    regime = res["regime"]
    assess = res.get("assessment") or {}
    coins = base.get("coins") or {}
    order = list(coins)
    slots = coin_slots(order)
    eq = base.get("equity") or {}
    paper = res.get("paper") or {}
    paper_returns = paper.get("returns_pct") or {}
    tone, word = STATUS_TEXT.get(assess.get("status", ""), ("", ""))
    dsr, pbo = base["dsr"], base["pbo"]

    out = [f'<section id="{esc(name)}"><h2>{esc(regime["label"])} '
           f'<span class="badge {tone}">{esc(word)}</span></h2>',
           f'<p class="muted">{esc(regime["start"])} to {esc(regime["end"])} (UTC). In-sample '
           f'{esc(res["split"]["in_sample"]["start"])} to {esc(res["split"]["in_sample"]["end"])} '
           f'({res["split"]["in_sample"]["bars"]:,} bars); out-of-sample from '
           f'{esc(res["split"]["out_of_sample"]["start"])} ({res["split"]["out_of_sample"]["bars"]:,} bars).</p>']

    if assess:
        out.append(f'<div class="verdict {tone}"><strong>{esc(assess["headline"])}.</strong><ul>'
                   + "".join(f'<li class="{esc(p["kind"])}">{esc(p["text"])}</li>' for p in assess["points"])
                   + "</ul></div>")

    paper_thr = paper.get("thresholds")
    out.append('<div class="tiles">')
    out.append(tile("Lag strategy, paper fills", pct(base["mean_oos_return"]), "mean of the small caps, out-of-sample"))
    out.append(tile("Buy-and-hold", pct(base["mean_bh_return"]), "same coins, same week"))
    out.append(tile("Lag strategy, realistic fills", pct(assess.get("realistic_return")),
                    str(assess.get("realistic_scenario") or "not tested")))
    out.append(tile("Thresholds (entry / hold)", f'{thr(base["best"]["entry"])} / {thr(base["best"]["hold"])}',
                    f'paper: {thr(paper_thr[0])} / {thr(paper_thr[1])}' if paper_thr else "paper: not reported"))
    out.append(tile("Deflated Sharpe Ratio", num(dsr.get("dsr")), f'{dsr.get("n_trials", 0)} configurations tried'))
    out.append(tile("Backtest overfitting (PBO)", pct(pbo.get("pbo"), 0, signed=False),
                    f'{pbo.get("n_splits", 0)} train / test splits'))
    out.append("</div>")

    if eq:
        out.append('<div class="two"><div><h3>Small-cap portfolio, out-of-sample</h3>'
                   '<p class="muted">Cumulative return, equal weight. Paper fill assumption.</p>')
        out.append(line_chart(eq["ts"], [
            {"name": "Lag strategy", "values": eq["portfolio"]["lag"], "cls": "s1"},
            {"name": "Buy-and-hold", "values": eq["portfolio"]["bh"], "cls": "ctx"},
            {"name": f'{cfg["leader"]} buy-and-hold', "values": eq.get("leader_bh") or [], "cls": "ctx2"},
        ], label_ends=True, aria="Portfolio cumulative return: lag strategy versus buy-and-hold"))
        out.append('</div><div><h3>Lag strategy by coin, out-of-sample</h3>'
                   '<p class="muted">Cumulative return per coin. Values are in the table below.</p>')
        out.append(line_chart(eq["ts"], [
            {"name": s, "values": eq["series"][s]["lag"], "cls": slots.get(s, "ctx")} for s in order if s in eq["series"]
        ], aria="Cumulative return of the lag strategy for each coin"))
        out.append("</div></div>")

    rows = []
    for s in order:
        c = coins[s]
        ref = paper_returns.get(s) or {}
        published = ([f'{ref["bh"]:+d}%' if "bh" in ref else "-", f'{ref["lag"]:+d}%' if "lag" in ref else "-"]
                     if paper_returns else [])
        rows.append([
            f'<i class="swatch {slots.get(s, "ctx")}"></i>{esc(s)}'
            + (' <span class="muted">reference</span>' if c["group"] == "reference" else ""),
            _delta(c["bh"]["total_return"]), _delta(c["lag"]["total_return"]), *published,
            f'{c["lag"]["n_trades"]:,}', pct(c["lag"]["hit_rate"], 0, signed=False),
            num(c["lag"]["avg_duration_bars"], 1), num(c["lag"]["sharpe"], 1),
            pct(c["lag"]["max_drawdown"], 1, signed=False),
            num(c["model"]["entry"]["auc"], 3), pct(c["oos_zero_trade_pct"] / 100, 0, signed=False),
        ])
    out.append("<h3>Per coin, out-of-sample</h3>")
    if paper_returns:
        out.append('<p class="muted">"Paper" columns are the values published for this regime '
                   "(truncated to whole percent).</p>")
    out.append(_table(["Coin", "Buy-and-hold", "Lag strategy"]
                      + (["Paper B&amp;H", "Paper lag"] if paper_returns else [])
                      + ["Trades", "Win rate", "Bars held", "Sharpe (ann.)", "Max drawdown", "Entry AUC",
                         "No-trade minutes"], rows))

    out.append('<div class="two"><div><h3>Threshold search, in-sample</h3>'
               '<p class="muted">Mean cumulative return of the small caps for every entry / hold pair.</p>'
               + grid_table(base["grid"], base["best"]) + heat_legend(SHARE_EDGES, as_share=True) + "</div>")
    out.append('<div><h3>The same pairs, out-of-sample</h3>'
               f'<p class="muted">The selected pair ranks {base.get("oos_rank_of_selected", "-")} of '
               f'{len(base["oos_grid"])} out-of-sample.</p>'
               + grid_table(base["oos_grid"], base["best"]) + "</div></div>")

    if base.get("execution"):
        out.append("<h3>Execution: what survives realistic fills?</h3>"
                   '<p class="muted">Out-of-sample mean return of the small caps, thresholds re-optimised in-sample '
                   "for each scenario.</p>")
        out.append(bar_chart([{"label": s["name"], "value": s["reoptimized"]["mean_return"]} for s in base["execution"]],
                             aria="Mean out-of-sample return by execution scenario"))
        rows = []
        for s in base["execution"]:
            spreads = [v for v in s["half_spread_bps"].values()]
            rows.append([esc(s["name"]), esc(s["spec"].get("fill", "close")),
                         num(sum(spreads) / len(spreads), 1) if spreads else "-",
                         _delta(s["same_thresholds"]["mean_return"]),
                         f'{thr(s["reoptimized"]["entry"])} / {thr(s["reoptimized"]["hold"])}',
                         _delta(s["reoptimized"]["mean_return"]),
                         f'{sum(s["reoptimized"]["trades"].values()):,}'])
        out.append(_table(["Scenario", "Fill", "Half-spread (bps, mean)", "Same thresholds", "Re-optimised thresholds",
                           "Re-optimised return", "Trades (all coins)"], rows))

    if base.get("exits"):
        rows = []
        for e in base["exits"]:
            real = e.get("realistic") or {}
            rows.append([esc(e["name"]), _delta(e["paper"]["mean_return"]), _delta(real.get("mean_return")),
                         num(e["paper"]["mean_trades"], 0), pct(e["paper"]["hit_rate"], 0, signed=False),
                         num(e["paper"]["avg_duration_bars"], 1), pct(e["paper"]["max_drawdown"], 1, signed=False)])
        out.append("<h3>Exit rules</h3>"
                   '<p class="muted">Same entry model; only the way the position is closed changes.</p>')
        out.append(_table(["Exit rule", "Paper fills", "Realistic fills", "Trades per coin", "Winning trades",
                           "Avg bars held", "Max drawdown"], rows))

    controls = {k: v for k, v in (res.get("controls") or {}).items() if "skipped" not in v}
    if controls:
        bars = [{"label": "baseline", "value": base["mean_oos_return"], "cls": "pos"},
                {"label": "buy-and-hold", "value": base["mean_bh_return"], "cls": "ctx"}]
        bars += [{"label": k, "value": v["mean_oos_return"], "cls": "ctx"} for k, v in controls.items()]
        out.append("<h3>Controls</h3>"
                   '<p class="muted">The whole procedure repeated with the signal removed or replaced. '
                   "Out-of-sample mean return of the small caps, paper fills.</p>")
        out.append(bar_chart(bars, aria="Out-of-sample mean return: baseline versus controls"))
        rows = [[esc(k), esc(", ".join(v.get("features") or [])),
                 f'{thr(v["best"]["entry"])} / {thr(v["best"]["hold"])}',
                 _delta(v["mean_is_return"]), _delta(v["mean_oos_return"])] for k, v in controls.items()]
        out.append(_table(["Control", "Features", "Thresholds", "In-sample", "Out-of-sample"], rows))

    quality = res.get("quality") or {}
    if quality.get("symbols"):
        rows = [[esc(s), f'{q["bars"]:,}', pct(q["coverage"], 2, signed=False), f'{q["zero_trade_bars"]:,}',
                 pct(q["zero_trade_pct"] / 100, 1, signed=False), f'{q["total_trades"]:,}']
                for s, q in quality["symbols"].items()]
        out.append("<details><summary>Data quality</summary>")
        out.append(f'<p class="muted">{quality.get("bars", 0):,} bars on the event clock, '
                   f'{quality.get("clock_gaps", 0)} gaps.</p>')
        out.append(_table(["Symbol", "Bars", "Coverage", "Bars without a trade", "Share without a trade",
                           "Trades"], rows))
        out.append("</details>")
    out.append("</section>")
    return "".join(out)


def _walk_forward_section(wf: dict, cfg: dict) -> str:
    symbols = list(wf["coins"])
    slots = coin_slots(symbols)
    assess = wf.get("assessment") or {}
    tone, word = STATUS_TEXT.get(assess.get("status", ""), ("", ""))
    out = [f'<section id="walk-forward"><h2>Walk-forward <span class="badge {tone}">{esc(word)}</span></h2>',
           f'<p class="muted">{esc(wf["start"])} to {esc(wf["end"])}: train {wf["train_days"]} days, test '
           f'{wf["test_days"]} days, step {wf["step_days"]} days. Out-of-sample weeks are stitched together.</p>']
    if assess:
        out.append(f'<div class="verdict {tone}"><strong>{esc(assess["headline"])}.</strong><ul>'
                   + "".join(f'<li class="{esc(p["kind"])}">{esc(p["text"])}</li>' for p in assess["points"])
                   + "</ul></div>")
    out += ['<div class="tiles">',
           tile("Lag strategy, paper fills", pct(wf["mean_oos_return"]), "stitched, mean of the small caps"),
           tile("Lag strategy, realistic fills", pct(wf.get("mean_realistic_return")),
                str(wf.get("realistic_scenario") or "not tested")),
           tile("Buy-and-hold", pct(wf["mean_bh_return"]), "same coins, same weeks"),
           tile("Profitable folds", f'{wf["positive_folds"]} of {len(wf["folds"])}', "out-of-sample weeks above zero"),
           tile("Deflated Sharpe Ratio", num(wf["dsr"].get("dsr")), f'{wf["dsr"].get("n_trials", 0)} configurations'),
           tile("Backtest overfitting (PBO)", pct(wf["pbo"].get("pbo"), 0, signed=False), ""),
           "</div>"]
    eq = wf["equity"]
    out.append('<div class="two"><div><h3>Small-cap portfolio</h3>')
    out.append(line_chart(eq["ts"], [
        {"name": "Lag strategy, paper fills", "values": eq["portfolio"]["lag"], "cls": "s1"},
        {"name": "Lag strategy, realistic fills", "values": eq["portfolio"].get("realistic") or [], "cls": "s2"},
        {"name": "Buy-and-hold", "values": eq["portfolio"]["bh"], "cls": "ctx"},
    ], label_ends=True, aria="Walk-forward portfolio cumulative return"))
    out.append("</div><div><h3>Lag strategy by coin</h3>")
    out.append(line_chart(eq["ts"], [{"name": s, "values": eq["series"][s]["lag"], "cls": slots[s]} for s in symbols],
                          aria="Walk-forward cumulative return per coin"))
    out.append("</div></div><h3>Folds</h3>")
    rows = [[str(f["index"]), esc(f["oos_start"]), esc(f["oos_end"]),
             f'{thr(f["best"]["entry"])} / {thr(f["best"]["hold"])}', _delta(f["mean_is_return"]),
             _delta(f["mean_oos_return"]), _delta(f.get("mean_realistic_return")), _delta(f["mean_bh_return"]),
             str(f["oos_rank_of_selected"])]
            for f in wf["folds"]]
    out.append(_table(["Fold", "Test from", "Test to", "Thresholds", "In-sample", "Paper fills", "Realistic fills",
                       "Buy-and-hold", "Out-of-sample rank"], rows))
    rows = [[f'<i class="swatch {slots[s]}"></i>{esc(s)}', _delta(c["bh"]["total_return"]),
             _delta(c["lag"]["total_return"]), _delta((c.get("realistic") or {}).get("total_return")),
             f'{c["lag"]["n_trades"]:,}', pct(c["lag"]["hit_rate"], 0, signed=False), num(c["lag"]["sharpe"], 1),
             pct(c["lag"]["max_drawdown"], 1, signed=False)] for s, c in wf["coins"].items()]
    out.append("<h3>Per coin, stitched out-of-sample</h3>")
    out.append(_table(["Coin", "Buy-and-hold", "Lag, paper fills", "Lag, realistic fills", "Trades", "Win rate",
                       "Sharpe (ann.)", "Max drawdown"], rows))
    out.append("</section>")
    return "".join(out)


def _css() -> str:
    steps = "".join(f".p{i}{{background:var(--p{i});color:var(--p{i}-ink)}}.n{i}{{background:var(--n{i});"
                    f"color:var(--n{i}-ink)}}" for i in range(1, 7))

    def ramp(blue: list[str], red: list[str], dark: bool) -> str:
        ink_dark, ink_light = "#0b0b0b", "#ffffff"
        css = ""
        for i in range(6):
            strong = i >= 3
            blue_ink = (ink_dark if strong else ink_light) if dark else (ink_light if strong else ink_dark)
            css += f"--p{i + 1}:{blue[i]};--p{i + 1}-ink:{blue_ink};--n{i + 1}:{red[i]};--n{i + 1}-ink:{blue_ink};"
        return css

    light = ("--page:#f9f9f9;--surface:#ffffff;--ink:#191919;--ink2:#666666;--grid:#e7e7e7;--axis:#c2c2c2;"
             "--border:rgba(11,11,11,0.10);--h0:#efefef;--ctx:#9a9a9a;--ctx2:#c2c2c2;--up:#006c10;--down:#b3261e;"
             "--good:#0aac23;--warn:#b26a00;--bad:#dc3c3d;--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;"
             "--s5:#ee7fac;--s6:#008a17;--s7:#6a4ce2;--neg:#dc3c3d;" + ramp(BLUE_STEPS, RED_STEPS, False))
    dark = ("--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;"
            "--border:rgba(255,255,255,0.10);--h0:#383838;--ctx:#8a8a8a;--ctx2:#5c5c5c;--up:#53c556;--down:#f08080;"
            "--good:#0aac23;--warn:#fbb315;--bad:#eb6263;--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;"
            "--s5:#e24d8b;--s6:#0aac23;--s7:#9887ef;--neg:#eb6263;" + ramp(BLUE_STEPS_DARK, RED_STEPS_DARK, True))
    series = "".join(f".line.s{i},.swatch.s{i}{{stroke:var(--s{i});background:var(--s{i})}}.dot.s{i}{{fill:var(--s{i})}}"
                     for i in range(1, 8))
    return f"""
:root{{color-scheme:light;{light}}}
@media (prefers-color-scheme: dark){{:root:not([data-theme="light"]){{color-scheme:dark;{dark}}}}}
:root[data-theme="dark"]{{color-scheme:dark;{dark}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:24px 16px 64px}}
h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:19px;margin:0 0 4px}} h3{{font-size:15px;margin:22px 0 4px}}
section{{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:20px;margin-top:20px}}
.muted{{color:var(--ink2)}} p{{margin:4px 0 10px}} small{{display:block;font-size:10px;font-weight:400}}
.up{{color:var(--up)}} .down{{color:var(--down)}}
.badge{{font-size:12px;font-weight:600;padding:2px 8px;border-radius:999px;border:1px solid var(--border);
  vertical-align:middle;color:var(--ink)}}
.badge.good::before{{content:"\\2713  ";color:var(--good)}} .badge.warn::before{{content:"!  ";color:var(--warn)}}
.badge.bad::before{{content:"\\00d7  ";color:var(--bad)}}
.verdict{{border-left:4px solid var(--axis);padding:10px 14px;background:var(--page);border-radius:4px;margin:10px 0}}
.verdict.good{{border-color:var(--good)}} .verdict.warn{{border-color:var(--warn)}} .verdict.bad{{border-color:var(--bad)}}
.verdict ul{{margin:6px 0 0;padding-left:18px}} .verdict li{{margin:3px 0}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0}}
.tile{{border:1px solid var(--border);border-radius:8px;padding:10px 12px}}
.tlabel{{color:var(--ink2);font-size:12px}} .tvalue{{font-size:22px;font-weight:600}} .tnote{{color:var(--ink2);font-size:12px}}
.two{{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:20px}}
.chart{{position:relative}} .chart svg{{width:100%;height:auto;display:block;outline:none}}
.grid{{stroke:var(--grid);stroke-width:1}} .axis{{stroke:var(--axis);stroke-width:1}}
.tick{{fill:var(--ink2);font-size:11px;font-variant-numeric:tabular-nums}}
.line{{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round;background:none!important}}
.line.ctx{{stroke:var(--ctx)}} .line.ctx2{{stroke:var(--ctx2)}} .dot{{stroke:var(--surface);stroke-width:2}}
.dot.ctx{{fill:var(--ctx)}} .dot.ctx2{{fill:var(--ctx2)}}
.endlabel{{fill:var(--ink2);font-size:11px}} .endlabel .strong{{fill:var(--ink);font-weight:600}}
.cross{{stroke:var(--axis);stroke-width:1}}
.legend{{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--ink2);margin:2px 0 6px}}
.key{{display:inline-flex;align-items:center;gap:6px}}
.swatch{{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}}
.swatch.ctx{{background:var(--ctx)}} .swatch.ctx2{{background:var(--ctx2)}} .key .swatch{{margin:0}}
{series}
.tip{{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--border);border-radius:6px;
  padding:6px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.18);min-width:150px;z-index:2}}
.tip .when{{color:var(--ink2);margin-bottom:2px}} .tip .row{{display:flex;align-items:center;gap:6px}}
.tip .val{{font-weight:600;margin-left:auto;padding-left:12px;font-variant-numeric:tabular-nums}}
.bars{{margin:8px 0 12px}} .barrow{{display:grid;grid-template-columns:230px 1fr;align-items:center;gap:8px;padding:3px 0}}
.barrow:hover .bar{{filter:brightness(1.12)}} .barlabel{{font-size:13px}}
.track{{padding:0 70px}} .inner{{position:relative;height:18px}}
.zero{{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--axis)}}
.bar{{position:absolute;top:1px;height:16px}} .bar.right{{border-radius:0 4px 4px 0}} .bar.left{{border-radius:4px 0 0 4px}}
.bar.pos{{background:var(--s1)}} .bar.neg{{background:var(--neg)}} .bar.ctx{{background:var(--ctx)}}
.barval{{position:absolute;top:0;font-size:12px;white-space:nowrap;font-variant-numeric:tabular-nums}}
.tablewrap{{overflow-x:auto}} table{{border-collapse:collapse;width:100%}}
table.data th,table.data td{{padding:6px 10px;border-bottom:1px solid var(--grid);text-align:left;white-space:nowrap}}
table.data th{{color:var(--ink2);font-weight:500;font-size:12px}} .num{{text-align:right!important;font-variant-numeric:tabular-nums}}
table.heatmap{{border-collapse:separate;border-spacing:2px;width:auto}}
table.heatmap th{{font-size:12px;color:var(--ink2);font-weight:500;padding:4px 8px;font-variant-numeric:tabular-nums}}
table.heatmap td{{min-width:74px;padding:8px 10px;text-align:right;border-radius:3px;font-variant-numeric:tabular-nums}}
.h0{{background:var(--h0);color:var(--ink)}} {steps}
td.chosen{{outline:2px solid var(--ink);outline-offset:-2px;font-weight:600}}
.legend.heat{{align-items:center;gap:4px 6px;margin-top:8px}} .hcell{{display:inline-block;width:14px;height:14px;border-radius:2px}}
details{{margin-top:16px}} summary{{cursor:pointer;color:var(--ink2)}}
footer{{color:var(--ink2);font-size:12px;margin-top:24px}}
@media (max-width:640px){{.barrow{{grid-template-columns:1fr}}.track{{padding:0 60px}}}}
"""


_SCRIPT = """
document.querySelectorAll('.linechart').forEach(function (box) {
  var data = JSON.parse(box.dataset.chart), svg = box.querySelector('svg'), tip = box.querySelector('.tip');
  var g = data.geom, n = data.ts.length, ns = 'http://www.w3.org/2000/svg';
  var cross = document.createElementNS(ns, 'line');
  cross.setAttribute('class', 'cross'); cross.setAttribute('y1', g.top); cross.setAttribute('y2', g.top + g.h);
  cross.style.display = 'none'; svg.appendChild(cross);
  var current = n - 1;
  function show(i) {
    current = Math.max(0, Math.min(n - 1, i));
    var x = g.left + (n > 1 ? g.w * current / (n - 1) : 0);
    cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.style.display = '';
    while (tip.firstChild) tip.removeChild(tip.firstChild);
    var when = document.createElement('div'); when.className = 'when';
    when.textContent = new Date(data.ts[current]).toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
    tip.appendChild(when);
    data.series.slice().sort(function (a, b) { return b.values[current] - a.values[current]; }).forEach(function (s) {
      var row = document.createElement('div'); row.className = 'row';
      var key = document.createElement('i'); key.className = 'swatch ' + s.cls;
      var name = document.createElement('span'); name.textContent = s.name;
      var val = document.createElement('span'); val.className = 'val';
      var v = s.values[current]; val.textContent = (v >= 0 ? '+' : '') + v.toFixed(1) + data.unit;
      row.appendChild(key); row.appendChild(name); row.appendChild(val); tip.appendChild(row);
    });
    tip.hidden = false;
    var scale = svg.getBoundingClientRect().width / g.width, px = x * scale;
    var left = px + 14; if (left + tip.offsetWidth > box.clientWidth) left = px - tip.offsetWidth - 14;
    tip.style.left = Math.max(0, left) + 'px';
    tip.style.top = (svg.getBoundingClientRect().top - box.getBoundingClientRect().top + 8) + 'px';
  }
  function hide() { tip.hidden = true; cross.style.display = 'none'; }
  svg.addEventListener('pointermove', function (ev) {
    var r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * g.width;
    show(Math.round((x - g.left) / g.w * (n - 1)));
  });
  svg.addEventListener('pointerleave', hide);
  svg.addEventListener('focus', function () { show(current); });
  svg.addEventListener('blur', hide);
  svg.addEventListener('keydown', function (ev) {
    var step = ev.shiftKey ? 10 : 1;
    if (ev.key === 'ArrowLeft') { show(current - step); ev.preventDefault(); }
    if (ev.key === 'ArrowRight') { show(current + step); ev.preventDefault(); }
  });
});
"""


def render_html(results: dict[str, Any]) -> str:
    cfg = results["config"]
    regimes = results.get("regimes") or {}
    wf = results.get("walk_forward")
    out = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           f'<title>Crypto Currency Compare - {esc(results["run_id"])}</title><style>{_css()}</style></head><body><main>',
           "<h1>Crypto Currency Compare</h1>",
           f'<p class="muted">Run {esc(results["run_id"])} &middot; created '
           f'{esc(str(results.get("created_at", ""))[:16].replace("T", " "))} UTC '
           f'&middot; {esc(results.get("elapsed_seconds", "-"))}s &middot; engine {esc(results.get("engine_version", ""))}. '
           f'Leader {esc(cfg["leader"])}; small caps {esc(", ".join(cfg["universe"]["small_caps"]))}; '
           f'references {esc(", ".join(cfg["universe"]["references"]) or "none")}; fee {cfg["fee_rate"]:.2%} per trade; '
           f'threshold selection: {esc(cfg["selection"]["mode"].replace("_", "-"))}; '
           f'features: {esc(cfg["model"]["feature_set"])}.</p>']

    if regimes:
        rows = []
        for name, res in regimes.items():
            assess = res.get("assessment") or {}
            tone, word = STATUS_TEXT.get(assess.get("status", ""), ("", "-"))
            base = res["baseline"]
            paper_thr = (res.get("paper") or {}).get("thresholds")
            rows.append([
                f'<a href="#{esc(name)}">{esc(res["regime"]["label"])}</a>',
                f'<span class="badge {tone}">{esc(word)}</span>',
                f'{thr(base["best"]["entry"])} / {thr(base["best"]["hold"])}',
                f'{thr(paper_thr[0])} / {thr(paper_thr[1])}' if paper_thr else "-",
                _delta(base["mean_bh_return"]), _delta(base["mean_oos_return"]),
                _delta(assess.get("realistic_return")), num(base["dsr"].get("dsr")),
                pct(base["pbo"].get("pbo"), 0, signed=False),
            ])
        out.append("<section><h2>Summary</h2>"
                   '<p class="muted">Out-of-sample week of each regime. Returns are the mean over the small caps. '
                   '"Paper fills" assumes every order fills at the close that produced the signal; "realistic fills" '
                   "uses the next bar's open plus an estimated half-spread.</p>")
        out.append(_table(["Regime", "Verdict", "Thresholds (entry / hold)", "Paper's thresholds", "Buy-and-hold",
                           "Lag, paper fills", "Lag, realistic fills", "DSR", "PBO"], rows))
        out.append("</section>")
        for name, res in regimes.items():
            out.append(_regime_section(name, res, cfg))
    if wf:
        out.append(_walk_forward_section(wf, cfg))

    out.append(f'<footer><p>{esc(results.get("disclaimer", ""))}</p>'
               "<p>Method: Kurihara &amp; Matsumoto (2026), Price Transmission from Bitcoin to Altcoins, "
               "Asia-Pacific Financial Markets. Two LightGBM classifiers per coin predict whether the next "
               "one-minute return exceeds an entry / hold threshold from the previous minute's leader and coin "
               "returns. Thresholds maximise the mean in-sample return of the small caps; the final week is "
               "out-of-sample. Deflated Sharpe Ratio: Bailey &amp; Lopez de Prado (2014). PBO: Bailey, Borwein, "
               "Lopez de Prado &amp; Zhu (2014). Half-spread: Roll (1984) estimate on in-sample returns.</p></footer>")
    out.append(f"</main><script>{_SCRIPT}</script></body></html>")
    return "".join(out)


# --------------------------------------------------------------------------- CSV
def _write_csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def write_reports(results: dict[str, Any], run_dir: Path) -> dict[str, str]:
    """Write ``report.html`` and the CSV tables for a run; returns ``{kind: filename}``."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    perf, grid, execution, exits, controls = [], [], [], [], []
    for name, res in (results.get("regimes") or {}).items():
        base = res["baseline"]
        paper = (res.get("paper") or {}).get("returns_pct") or {}
        for sym, c in (base.get("coins") or {}).items():
            ref = paper.get(sym) or {}
            perf.append([name, sym, c["group"], base["best"]["entry"], base["best"]["hold"],
                         c["bh"]["total_return"], c["lag"]["total_return"], ref.get("bh"), ref.get("lag"),
                         c["lag"]["sharpe"], c["lag"]["max_drawdown"], c["lag"]["n_trades"], c["lag"]["hit_rate"],
                         c["lag"]["avg_trade_return"], c["lag"]["avg_duration_bars"], c["lag"]["exposure"],
                         c["is_lag_return"], c["model"]["entry"]["auc"], c["model"]["hold"]["auc"]])
        oos = {(r["entry"], r["hold"]): r for r in base["oos_grid"]}
        for row in base["grid"]:
            o = oos.get((row["entry"], row["hold"]), {})
            grid.append([name, row["entry"], row["hold"], row["mean_return"], o.get("mean_return"), o.get("sharpe"),
                         row["entry"] == base["best"]["entry"] and row["hold"] == base["best"]["hold"]])
        for s in base.get("execution") or []:
            execution.append([name, s["name"], s["spec"].get("fill", "close"), s["same_thresholds"]["mean_return"],
                              s["reoptimized"]["entry"], s["reoptimized"]["hold"], s["reoptimized"]["mean_return"],
                              sum(s["reoptimized"]["trades"].values())])
        for e in base.get("exits") or []:
            real = e.get("realistic") or {}
            exits.append([name, e["name"], e["paper"]["mean_return"], real.get("mean_return"),
                          e["paper"]["mean_trades"], e["paper"]["hit_rate"], e["paper"]["avg_duration_bars"]])
        controls.append([name, "baseline", base["best"]["entry"], base["best"]["hold"], base["mean_is_return"],
                         base["mean_oos_return"], base["dsr"].get("dsr"), base["pbo"].get("pbo")])
        for key, c in (res.get("controls") or {}).items():
            if "skipped" in c:
                continue
            controls.append([name, key, c["best"]["entry"], c["best"]["hold"], c["mean_is_return"],
                             c["mean_oos_return"], c["dsr"].get("dsr"), c["pbo"].get("pbo")])

    if perf:
        _write_csv(run_dir / "performance.csv",
                   ["regime", "coin", "group", "entry_threshold", "hold_threshold", "bh_return", "lag_return",
                    "paper_bh_pct", "paper_lag_pct", "sharpe_annual", "max_drawdown", "trades", "hit_rate",
                    "avg_trade_return", "avg_duration_bars", "exposure", "in_sample_lag_return", "entry_auc",
                    "hold_auc"], perf)
        _write_csv(run_dir / "grid_search.csv",
                   ["regime", "entry_threshold", "hold_threshold", "in_sample_mean_return",
                    "out_of_sample_mean_return", "out_of_sample_sharpe_annual", "selected"], grid)
        _write_csv(run_dir / "execution.csv",
                   ["regime", "scenario", "fill", "return_same_thresholds", "reopt_entry", "reopt_hold",
                    "return_reoptimized", "trades_reoptimized"], execution)
        _write_csv(run_dir / "exits.csv",
                   ["regime", "exit_rule", "return_paper_fills", "return_realistic_fills", "trades_per_coin",
                    "hit_rate", "avg_duration_bars"], exits)
        _write_csv(run_dir / "controls.csv",
                   ["regime", "variant", "entry_threshold", "hold_threshold", "in_sample_mean_return",
                    "out_of_sample_mean_return", "dsr", "pbo"], controls)
        files.update(performance="performance.csv", grid_search="grid_search.csv", execution="execution.csv",
                     exits="exits.csv", controls="controls.csv")

    wf = results.get("walk_forward")
    if wf:
        _write_csv(run_dir / "folds.csv",
                   ["fold", "is_start", "oos_start", "oos_end", "entry_threshold", "hold_threshold",
                    "in_sample_mean_return", "out_of_sample_mean_return", "realistic_mean_return",
                    "bh_mean_return", "oos_rank_of_selected"],
                   [[f["index"], f["is_start"], f["oos_start"], f["oos_end"], f["best"]["entry"], f["best"]["hold"],
                     f["mean_is_return"], f["mean_oos_return"], f.get("mean_realistic_return"),
                     f["mean_bh_return"], f["oos_rank_of_selected"]] for f in wf["folds"]])
        _write_csv(run_dir / "performance.csv",
                   ["coin", "bh_return", "lag_return", "lag_return_realistic", "sharpe_annual", "max_drawdown",
                    "trades", "hit_rate"],
                   [[s, c["bh"]["total_return"], c["lag"]["total_return"],
                     (c.get("realistic") or {}).get("total_return"), c["lag"]["sharpe"],
                     c["lag"]["max_drawdown"], c["lag"]["n_trades"], c["lag"]["hit_rate"]]
                    for s, c in wf["coins"].items()])
        files.update(folds="folds.csv", performance="performance.csv")

    (run_dir / "report.html").write_text(render_html(results), encoding="utf-8")
    files["report"] = "report.html"
    return files


def write_stats_files(stats: dict[str, Any], out_dir: Path) -> dict[str, str]:
    """CSV + JSON output of ``stats_analysis.analyze``."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lags = stats["lags"]
    _write_csv(out_dir / "cross_correlation.csv", ["symbol"] + [f"lag_{k:+d}" for k in lags] + ["isi", "peak_lag"],
               [[s] + list(stats["xcorr"][s]) + [stats["isi"][s], stats["peak_lag"][s]] for s in stats["symbols"]])
    _write_csv(out_dir / "granger.csv",
               ["symbol", "leader_to_alt_f", "leader_to_alt_p", "alt_to_leader_f", "alt_to_leader_p", "autocorr1",
                "roll_half_spread_bps", "trades", "zero_trade_pct"],
               [[s, stats["granger"][s]["leader_to_alt"]["f"], stats["granger"][s]["leader_to_alt"]["p"],
                 stats["granger"][s]["alt_to_leader"]["f"], stats["granger"][s]["alt_to_leader"]["p"],
                 stats["autocorr1"][s], stats["roll_half_spread_bps"][s], stats["trades"][s],
                 stats["zero_trade_pct"][s]] for s in stats["symbols"]])
    write_json(out_dir / "stats.json", stats)
    return {"cross_correlation": "cross_correlation.csv", "granger": "granger.csv", "stats": "stats.json"}
