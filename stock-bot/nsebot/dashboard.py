"""A single self-contained HTML dashboard (no internet needed to open it):
KPI tiles, sector allocation, paper-trading equity curve vs Nifty, past pick
results, and holdings / picks tables."""
from __future__ import annotations

import datetime as dt
from html import escape

import pandas as pd

from . import DISCLAIMER

CSS = """
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;
 --text-secondary:#666666;--grid:#e4e4e4;--series-1:#257de0;--series-2:#f47230;
 --pos:#257de0;--neg:#ec4647;--border:#dddddd}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{
 color-scheme:dark;--surface-1:#191919;--surface-2:#222222;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--series-2:#e76624;
 --pos:#338ced;--neg:#eb6263;--border:#3a3a3a}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222222;
 --text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;
 --series-2:#e76624;--pos:#338ced;--neg:#eb6263;--border:#3a3a3a}
body{margin:0}
.viz-root{background:var(--surface-1);color:var(--text-primary);min-height:100vh;
 font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px;box-sizing:border-box}
.wrap{max-width:1040px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:0 0 12px}
.muted{color:var(--text-secondary)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:20px 0}
.tile{background:var(--surface-2);border-radius:10px;padding:14px 16px}
.tile .label{color:var(--text-secondary);font-size:12px}
.tile .value{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:2px}
.tile .sub{color:var(--text-secondary);font-size:12px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:16px}
.card{background:var(--surface-2);border-radius:10px;padding:16px;margin-bottom:16px}
svg text{fill:var(--text-secondary);font-size:11px}
svg .lbl{fill:var(--text-primary)}
.legend{display:flex;gap:16px;font-size:12px;color:var(--text-secondary);margin-bottom:6px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:13px}
th,td{padding:6px 8px;border-bottom:1px solid var(--border);text-align:right}
th:first-child,td:first-child{text-align:left}th{color:var(--text-secondary);font-weight:500}
.hit:hover{fill:var(--text-primary);fill-opacity:.06}
details summary{cursor:pointer;color:var(--text-secondary);font-size:12px;margin-top:8px}
"""


def _inr(x) -> str:
    if x is None or pd.isna(x):
        return "-"
    a = abs(x)
    s = f"₹{a / 1e7:,.2f} cr" if a >= 1e7 else f"₹{a / 1e5:,.2f} L" if a >= 1e5 else f"₹{a:,.0f}"
    return f"-{s}" if x < 0 else s


def _pct(x) -> str:
    return "-" if x is None or pd.isna(x) else f"{x:+.1%}"


def tile(label: str, value: str, sub: str = "") -> str:
    return (f'<div class="tile"><div class="label">{escape(label)}</div>'
            f'<div class="value">{escape(value)}</div><div class="sub">{escape(sub)}</div></div>')


def bar_chart_h(items: list[tuple[str, float]], fmt=lambda v: f"{v:.0%}") -> str:
    """Horizontal bars, one hue (magnitude), labelled at the bar end."""
    if not items:
        return '<p class="muted">No holdings yet.</p>'
    w, row, left, right = 480, 28, 96, 48
    h = row * len(items) + 8
    mx = max(v for _, v in items) or 1
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px" role="img" '
           f'aria-label="Allocation by sector">']
    for i, (name, v) in enumerate(items):
        y = 4 + i * row
        bw = max((w - left - right) * v / mx, 2)
        out.append(f'<text x="{left - 8}" y="{y + 15}" text-anchor="end" class="lbl">{escape(name)}</text>'
                   f'<rect x="{left}" y="{y + 4}" width="{bw:.1f}" height="14" rx="4" fill="var(--series-1)">'
                   f'<title>{escape(name)}: {fmt(v)}</title></rect>'
                   f'<text x="{left + bw + 6:.1f}" y="{y + 15}">{fmt(v)}</text>')
    out.append("</svg>")
    return "".join(out)


def line_chart(df: pd.DataFrame, series: list[tuple[str, str, str]]) -> str:
    """Lines on one shared axis (values indexed to 100). series = [(column, label, css var)]."""
    df = df.dropna(how="all", subset=[c for c, _, _ in series])
    if len(df) < 2:
        return '<p class="muted">The equity curve appears after two or more daily runs.</p>'
    w, h, l, r, t, b = 480, 240, 40, 70, 12, 28
    vals = pd.concat([df[c] for c, _, _ in series]).dropna()
    lo, hi = float(vals.min()), float(vals.max())
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    n = len(df)
    x = lambda i: l + (w - l - r) * i / (n - 1)  # noqa: E731
    y = lambda v: t + (h - t - b) * (1 - (v - lo) / (hi - lo))  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px" role="img" '
           f'aria-label="Equity curve">']
    for k in range(5):  # recessive grid
        v = lo + (hi - lo) * k / 4
        out.append(f'<line x1="{l}" x2="{w - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"/>'
                   f'<text x="{l - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{v:.0f}</text>')
    dates = list(df.index)
    for k in sorted({0, n // 2, n - 1}):
        out.append(f'<text x="{x(k):.1f}" y="{h - 8}" text-anchor="middle">{dates[k]:%d %b %y}</text>')
    for col, label, color in series:
        pts = [(x(i), y(v)) for i, v in enumerate(df[col]) if pd.notna(v)]
        if not pts:
            continue
        path = " ".join(f"{'M' if i == 0 else 'L'}{px:.1f},{py:.1f}" for i, (px, py) in enumerate(pts))
        out.append(f'<path d="{path}" fill="none" stroke="var({color})" stroke-width="2" '
                   f'stroke-linejoin="round"/>')
        out.append(f'<text x="{pts[-1][0] + 6:.1f}" y="{pts[-1][1] + 4:.1f}" class="lbl">'
                   f'{escape(label)} {df[col].dropna().iloc[-1]:.0f}</text>')
    step = (w - l - r) / max(n - 1, 1)
    for i, d in enumerate(dates):  # wide hover targets, one per day
        tip = f"{d:%d %b %Y}: " + ", ".join(
            f"{lab} {df[c].iloc[i]:.1f}" for c, lab, _ in series if pd.notna(df[c].iloc[i]))
        out.append(f'<rect class="hit" x="{x(i) - step / 2:.1f}" y="{t}" width="{step:.1f}" '
                   f'height="{h - t - b}" fill="transparent"><title>{escape(tip)}</title></rect>')
    out.append("</svg>")
    return "".join(out)


def bars_diverging(df: pd.DataFrame) -> str:
    """One bar per past pick: return above/below a zero baseline."""
    if df.empty:
        return '<p class="muted">No logged picks yet. They are recorded each time `scan` runs.</p>'
    df = df.tail(40)
    w, h, l, t, b = 980, 200, 44, 12, 16
    m = max(df["ret"].abs().max(), 0.01)
    zero = t + (h - t - b) / 2
    scale = (h - t - b) / 2 / m
    bw = min((w - l - 8) / len(df), 64)
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px" role="img" '
           f'aria-label="Past pick returns">',
           f'<text x="{l - 6}" y="{t + 4}" text-anchor="end">{m:+.0%}</text>',
           f'<text x="{l - 6}" y="{h - b + 4}" text-anchor="end">{-m:+.0%}</text>']
    for i, r in enumerate(df.itertuples()):
        hgt = max(abs(r.ret) * scale, 1)
        y0 = zero - hgt if r.ret >= 0 else zero
        color = "var(--pos)" if r.ret >= 0 else "var(--neg)"
        out.append(f'<rect x="{l + i * bw + 1:.1f}" y="{y0:.1f}" width="{max(bw - 2, 1):.1f}" '
                   f'height="{hgt:.1f}" rx="2" fill="{color}"><title>{escape(r.date)} '
                   f'{escape(r.symbol)}: {r.ret:+.1%} ({escape(r.outcome)})</title></rect>')
    out.append(f'<line x1="{l}" x2="{l + bw * len(df) + 4:.1f}" y1="{zero}" y2="{zero}" stroke="var(--text-secondary)"/>'
               f'<text x="{l - 6}" y="{zero + 4}" text-anchor="end">0%</text>')
    if len(df) <= 15:  # few bars: name them
        for i, r in enumerate(df.itertuples()):
            ty = zero + 12 if r.ret >= 0 else zero - 5
            out.append(f'<text x="{l + i * bw + bw / 2:.1f}" y="{ty:.1f}" text-anchor="middle" '
                       f'font-size="9">{escape(r.symbol[:9])}</text>')
    out.append("</svg>")
    return "".join(out)


def table(df: pd.DataFrame, cols: list[tuple[str, str, callable]]) -> str:
    head = "".join(f"<th>{escape(lab)}</th>" for _, lab, _ in cols)
    body = "".join("<tr>" + "".join(f"<td>{escape(f(row[c]))}</td>" for c, _, f in cols) + "</tr>"
                   for _, row in df.iterrows())
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def build(holdings: pd.DataFrame, xirr: float | None, equity: pd.DataFrame,
          picks: pd.DataFrame, capital: float, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    tiles = []
    if not holdings.empty:
        inv, val = holdings["invested"].sum(), holdings["value"].sum()
        tiles += [tile("Portfolio value", _inr(val), f"invested {_inr(inv)}"),
                  tile("Unrealised P&L", _inr(val - inv), _pct(val / inv - 1)),
                  tile("XIRR", _pct(xirr) if xirr is not None else "-", "annualised, all cash flows")]
    eq_chart = '<p class="muted">Turn on paper trading to see this.</p>'
    if not equity.empty:
        e = equity.copy()
        e.index = pd.to_datetime(e["date"])
        e["Paper account"] = 100 * e["equity"] / capital
        nifty = pd.to_numeric(e["nifty"], errors="coerce")
        e["Nifty 50"] = 100 * nifty / nifty.dropna().iloc[0] if nifty.notna().any() else float("nan")
        tiles.append(tile("Paper account", _inr(e["equity"].iloc[-1]),
                          f"{_pct(e['equity'].iloc[-1] / capital - 1)} since start"))
        eq_chart = ('<div class="legend"><span><span class="sw" style="background:var(--series-1)"></span>'
                    'Paper account</span><span><span class="sw" style="background:var(--series-2)">'
                    '</span>Nifty 50</span></div>' +
                    line_chart(e, [("Paper account", "Paper", "--series-1"),
                                   ("Nifty 50", "Nifty", "--series-2")]))
    if not picks.empty:
        closed = picks[picks.outcome.isin(["target", "stopped"])]
        tiles.append(tile("Past picks", f"{len(picks)}",
                          f"avg {_pct(picks.ret.mean())}, "
                          f"{(closed.outcome == 'target').mean():.0%} of closed hit target"
                          if len(closed) else f"avg {_pct(picks.ret.mean())}"))
    sectors = []
    if not holdings.empty:
        sectors = list(holdings.groupby("sector")["weight"].sum().sort_values(ascending=False).items())
    num = lambda v: "-" if v is None or pd.isna(v) else f"{v:,.2f}"  # noqa: E731
    hold_table = table(holdings, [
        ("symbol", "Symbol", str), ("qty", "Qty", lambda v: f"{v:g}"),
        ("avg_cost", "Avg cost", num), ("ltp", "Last", num), ("value", "Value", _inr),
        ("pnl", "P&L", _inr), ("pnl_pct", "P&L %", _pct),
        ("weight", "Weight", lambda v: f"{v:.0%}")]) if not holdings.empty else ""
    pick_table = table(picks.iloc[::-1].head(60), [
        ("date", "Date", str), ("symbol", "Symbol", str), ("entry", "Entry", num),
        ("exit_or_now", "Exit / now", num), ("ret", "Return", _pct),
        ("outcome", "Outcome", str)]) if not picks.empty else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Stock bot dashboard</title><style>{CSS}</style></head>
<body><div class="viz-root"><div class="wrap">
<h1>Stock bot dashboard</h1><div class="muted">Updated {today:%d %b %Y}</div>
<div class="tiles">{''.join(tiles)}</div>
<div class="grid2">
<div class="card"><h2>Allocation by sector</h2>{bar_chart_h(sectors)}</div>
<div class="card"><h2>Paper trading vs Nifty (start = 100)</h2>{eq_chart}</div>
</div>
<div class="card"><h2>Past picks: return to exit (or today)</h2>
<div class="legend"><span><span class="sw" style="background:var(--pos)"></span>Gain</span>
<span><span class="sw" style="background:var(--neg)"></span>Loss</span></div>
{bars_diverging(picks)}<details><summary>Show as table</summary>{pick_table}</details></div>
<div class="card"><h2>Holdings</h2>{hold_table or '<p class="muted">No holdings yet.</p>'}</div>
<p class="muted">{escape(DISCLAIMER)}</p>
</div></div></body></html>"""
