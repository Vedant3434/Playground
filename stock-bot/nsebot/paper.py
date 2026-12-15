"""Paper trading: follow the daily picks with pretend money, exiting at the
stop-loss or target, to see how the strategy does before risking real cash."""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

import pandas as pd

from .portfolio import Portfolio
from .screener import Pick

COST_RATE = 0.001  # per side: brokerage, STT, exchange charges, stamp duty (approx.)


def cash(pf: Portfolio, capital: float) -> float:
    return capital + sum(a for _, a in pf.cash_flows())


def first_exit(bars: pd.DataFrame, stop: float | None, target: float | None):
    """(date, price, reason) of the first bar that hits stop or target, else None.
    Gaps fill at the open; if one bar touches both, assume the stop (conservative)."""
    for ts, b in bars.iterrows():
        if stop is not None and b["Open"] <= stop:
            return ts.date(), float(b["Open"]), "stop (gap)"
        if stop is not None and b["Low"] <= stop:
            return ts.date(), stop, "stop"
        if target is not None and b["Open"] >= target:
            return ts.date(), float(b["Open"]), "target (gap)"
        if target is not None and b["High"] >= target:
            return ts.date(), target, "target"
    return None


def run(pf: Portfolio, picks: list[Pick], histories: dict[str, pd.DataFrame],
        capital: float, today: dt.date | None = None) -> list[str]:
    """Process exits for open paper positions, then buy today's new picks."""
    today = today or dt.date.today()
    log = []
    lots, _ = pf.replay()
    for sym, q in lots.items():
        h = histories.get(sym)
        if h is None:
            continue
        qty = sum(lot.qty for lot in q)
        stop, target = pf.levels(sym)
        bars = h[h.index.date > max(lot.date for lot in q)]
        hit = first_exit(bars, stop, target)
        if hit:
            d, px, why = hit
            pf.add("SELL", sym, qty, px, date=d, fees=qty * px * COST_RATE,
                   note=f"paper {why}", save=False)
            pnl = qty * (px - sum(lot.qty * lot.cost for lot in q) / qty)
            log.append(f"SOLD {sym} {qty:g} @ {px:,.2f} ({why}) P&L ₹{pnl:,.0f}")
    held = set(pf.replay()[0])
    for p in picks:
        if p.symbol in held:
            continue
        avail = cash(pf, capital)
        qty = min(p.qty, int(avail / (p.close * (1 + COST_RATE))))
        if qty <= 0:
            log.append(f"skip {p.symbol}: not enough paper cash (₹{avail:,.0f})")
            continue
        pf.add("BUY", p.symbol, qty, p.close, date=today, fees=qty * p.close * COST_RATE,
               stop=p.stop, target=p.target, note="paper", save=False, kind="trade")
        log.append(f"BOUGHT {p.symbol} {qty} @ {p.close:,.2f} (stop {p.stop:,.2f}, "
                   f"target {p.target:,.2f})")
    pf.save()
    return log


def record_equity(pf: Portfolio, histories: dict[str, pd.DataFrame], capital: float,
                  bench_close: float | None, path: Path, today: dt.date | None = None) -> dict:
    """Append today's paper account value (one row per day) for the equity curve."""
    today = today or dt.date.today()
    lots, _ = pf.replay()
    invested = sum(lot.qty * float(histories[s]["Close"].iloc[-1])
                   for s, q in lots.items() if s in histories for lot in q)
    row = {"date": today.isoformat(), "cash": round(cash(pf, capital), 2),
           "positions": round(invested, 2),
           "equity": round(cash(pf, capital) + invested, 2),
           "nifty": "" if bench_close is None else round(bench_close, 2)}
    rows = []
    if path.exists():
        with path.open(newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != row["date"]]
    rows.append(row)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        w.writeheader()
        w.writerows(rows)
    return row
