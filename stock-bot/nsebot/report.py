"""Plain-text formatting for the terminal, files and Telegram."""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

import pandas as pd

from . import DISCLAIMER
from .screener import Pick


def inr(x: float) -> str:
    if x is None or pd.isna(x):
        return "-"
    return f"-₹{-x:,.0f}" if x < 0 else f"₹{x:,.0f}"


def format_header(regime: str, date: dt.date | None = None) -> str:
    date = date or dt.date.today()
    return f"NSE daily report - {date:%a %d %b %Y}\n{regime}"


def format_trades(picks: list[Pick], info: dict) -> str:
    lines = ["SHORT-TERM TRADES (strong breakouts only)"]
    if not info.get("market_ok", True):
        lines.append(f"No new trades: {info['why_not']}.")
        if info.get("setups"):
            lines.append(f"({info['setups']} setups seen, skipped because of the market.)")
        return "\n".join(lines)
    if not picks:
        lines.append(f"No trade worth taking today ({info.get('scanned', 0)} stocks checked). "
                     "That's the normal case: waiting is part of the plan.")
        return "\n".join(lines)
    for i, p in enumerate(picks, 1):
        risk_pct = (p.close - p.stop) / p.close
        lines += [f"{i}. {p.symbol} ({p.sector})",
                  f"   Buy ~{p.close:,.2f} | Stop {p.stop:,.2f} (-{risk_pct:.1%}) | "
                  f"Target {p.target:,.2f} (+{(p.target - p.close) / p.close:.1%})",
                  f"   Size: {p.qty} shares ({inr(p.qty * p.close)}), risking about "
                  f"{inr(p.qty * (p.close - p.stop))}",
                  f"   Why: {', '.join(p.reasons)}"]
        lines += [f"   Warning: {w}" for w in p.warnings]
        lines += [f"   News: {n}" for n in p.news]
    return "\n".join(lines)


def format_core(picks, info: dict) -> str:
    lines = ["LONG-TERM IDEAS (weekly)"]
    if not picks:
        lines.append(f"Nothing passed the quality bar this week "
                     f"({info.get('shortlist', 0)} shortlisted, "
                     f"{info.get('missing', 0)} without fundamentals data).")
        return "\n".join(lines)
    for i, p in enumerate(picks, 1):
        lines += [f"{i}. {p.symbol} ({p.sector})  score {p.score:.0f}",
                  f"   Price {p.close:,.2f} | Buy zone {p.zone_low:,.0f}-{p.zone_high:,.0f} "
                  "(accumulate in parts)",
                  f"   Why: {', '.join(p.reasons)}"]
        lines += [f"   Warning: {w}" for w in p.warnings]
        lines += [f"   News: {n}" for n in p.news]
    lines.append("Exit only if the business weakens, not on price wobbles. "
                 "A shortlist for your own research, not a verdict.")
    return "\n".join(lines)


def finish(text: str) -> str:
    return f"{text}\n\n{DISCLAIMER}"


def format_holdings(h: pd.DataFrame) -> str:
    if h.empty:
        return "Portfolio is empty. Add a trade: python -m nsebot buy SYMBOL QTY PRICE"
    lines = [f"{'Symbol':<12}{'Type':<6}{'Qty':>6}{'Avg':>10}{'LTP':>10}{'Value':>12}"
             f"{'P&L':>11}{'P&L%':>8}{'Wt':>6}  Stop/Target"]
    for r in h.itertuples():
        lvls = "/".join("-" if v is None or pd.isna(v) else f"{v:,.0f}"
                        for v in (r.stop, r.target))
        lines.append(f"{r.symbol:<12}{r.kind:<6}{r.qty:>6.0f}{r.avg_cost:>10,.1f}"
                     f"{(r.ltp or float('nan')):>10,.1f}{inr(r.value):>12}"
                     f"{inr(r.pnl):>11}{r.pnl_pct:>8.1%}{r.weight:>6.0%}  {lvls}")
    inv, val = h["invested"].sum(), h["value"].sum()
    lines += ["", f"Invested {inr(inv)} | Value {inr(val)} | "
                  f"P&L {inr(val - inv)} ({val / inv - 1:+.1%})", "",
              "Sector allocation: " + ", ".join(
                  f"{s} {w:.0%}" for s, w in
                  h.groupby("sector")["weight"].sum().sort_values(ascending=False).items())]
    return "\n".join(lines)


def log_picks(picks: list, path: Path, date: dt.date | None = None) -> None:
    """Append today's picks so their later performance can be tracked."""
    date = (date or dt.date.today()).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.exists()
    if existing:
        with path.open(newline="") as f:
            if any(r["date"] == date for r in csv.DictReader(f)):
                return  # already logged today
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if not existing:
            w.writerow(["date", "symbol", "price", "stop", "target", "score"])
        for p in picks:
            w.writerow([date, p.symbol, p.close, getattr(p, "stop", ""),
                        getattr(p, "target", ""), p.score])


def evaluate_picks(rows: list[dict], hist: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Outcome of each logged pick: hit target, stopped out, or still open."""
    out = []
    for r in rows:
        h = hist.get(r["symbol"])
        if h is None or h.empty:
            continue
        entry = float(r["price"])
        after = h[h.index > pd.Timestamp(r["date"])]
        outcome, exit_px = "open", float(h["Close"].iloc[-1])
        if not r.get("stop"):  # long-term idea: no stop or target, just return so far
            out.append({"date": r["date"], "symbol": r["symbol"], "entry": entry,
                        "exit_or_now": round(exit_px, 2), "ret": exit_px / entry - 1,
                        "outcome": "holding"})
            continue
        stop, target = float(r["stop"]), float(r["target"])
        for low, high in zip(after["Low"], after["High"]):
            if low <= stop:
                outcome, exit_px = "stopped", stop
                break
            if high >= target:
                outcome, exit_px = "target", target
                break
        out.append({"date": r["date"], "symbol": r["symbol"], "entry": entry,
                    "exit_or_now": round(exit_px, 2), "ret": exit_px / entry - 1,
                    "outcome": outcome})
    return pd.DataFrame(out)
