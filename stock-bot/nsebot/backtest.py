"""Backtest of the short-term trade rules, day by day.

On each trading day, every stock that met all the breakout rules (with the
market filter on) is bought at that day's close, sized to risk 1% of the
account. Each trade exits at its stop-loss or target, whichever comes first
(gaps fill at the open; a bar touching both counts as a stop), or after
`max_hold_days`. Results are in R: the gain or loss as a multiple of the
amount risked.

The long-term core screen isn't backtested: it relies on today's fundamentals,
and point-in-time history for those isn't freely available.

Survivorship bias: by default it uses today's index members, which leaves out
stocks that were dropped (often the losers). Pass a membership file to fix
that: a CSV with columns symbol,from,to (to empty = still a member)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from . import indicators as ind
from .paper import first_exit
from .screener import MIN_BARS, plan, setup_mask, signal_frame

ROUND_TRIP_COST = 0.0025  # brokerage + STT + charges + slippage, approx.
MAX_OPEN = 5              # at most this many trades open at once


def load_members(path: str | Path) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    out = []
    with Path(path).open(newline="") as f:
        for r in csv.DictReader(f):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
            out.append((r["symbol"].upper(), pd.Timestamp(r["from"]),
                        pd.Timestamp(r["to"]) if r.get("to") else pd.Timestamp.max))
    return out


def members_on(members, day: pd.Timestamp) -> set[str]:
    return {s for s, a, b in members if a <= day <= b}


def backtest(histories: dict[str, pd.DataFrame], bench: pd.DataFrame, cfg: dict,
             members=None, vix: pd.Series | None = None, start=None) -> dict:
    """Replay the short-term trade rules day by day. `start` limits the test window."""
    t = cfg["trade"]
    bclose = bench["Close"]
    dates = bench.index
    frames = {s: signal_frame(df, bclose, cfg).reindex(dates)
              for s, df in histories.items() if len(df) >= MIN_BARS}
    empty = {"trades": pd.DataFrame(), "stats": {}, "missing_members": []}
    if not frames:
        return empty
    rs_pct = pd.DataFrame({s: f["rel_3m"] for s, f in frames.items()}).rank(axis=1, pct=True)
    setups = pd.DataFrame({s: setup_mask(f, cfg) for s, f in frames.items()}).fillna(False)
    signals = setups & (rs_pct >= t["min_rs_pct"])
    d50, d200 = ind.sma(bclose, 50), ind.sma(bclose, 200)
    mkt = (bclose > d50) & (d50 > d200)
    if vix is not None:
        mkt &= ~(vix.reindex(dates).ffill() > t["max_vix"])

    first = MIN_BARS if start is None else max(MIN_BARS, int(dates.searchsorted(pd.Timestamp(start))))
    trades, open_until = [], {}
    for i in range(first, len(dates) - 1):
        d = dates[i]
        open_until = {s: e for s, e in open_until.items() if e > d}
        if not mkt.iloc[i] or not signals.iloc[i].any():
            continue
        allowed = members_on(members, d) if members else None
        cands = [s for s in signals.columns[signals.iloc[i].to_numpy()]
                 if s not in open_until and (allowed is None or s in allowed)]
        cands.sort(key=lambda s: frames[s]["vol_ratio"].iloc[i], reverse=True)
        for s in cands[: t["max_trades"]]:
            if len(open_until) >= MAX_OPEN:
                break
            f = frames[s].iloc[i]
            entry = float(f.close)
            stop, target, _ = plan(entry, float(f.atr), cfg)
            fwd = histories[s].loc[d:].iloc[1: t["max_hold_days"] + 1]
            if fwd.empty:
                continue
            hit = first_exit(fwd, stop, target)
            if hit:
                exit_day, exit_px, why = pd.Timestamp(hit[0]), hit[1], hit[2].split(" ")[0]
            else:
                exit_day, exit_px, why = fwd.index[-1], float(fwd["Close"].iloc[-1]), "time"
            net = exit_px * (1 - ROUND_TRIP_COST / 2) - entry * (1 + ROUND_TRIP_COST / 2)
            trades.append({"entry_date": d.date(), "symbol": s, "entry": round(entry, 2),
                           "exit_date": exit_day.date(), "exit": round(exit_px, 2),
                           "exit_type": why, "ret": net / entry,
                           "r": net / (entry - stop),
                           "days": int(len(fwd.loc[:exit_day]))})
            open_until[s] = exit_day
    if not trades:
        return empty
    tr = pd.DataFrame(trades).sort_values("exit_date").reset_index(drop=True)
    # Equity: each trade risks 1% of the account at the time it closes (an approximation).
    curve = (1 + cfg["risk"]["risk_per_trade"] * tr["r"]).cumprod()
    start, end = dates[min(first, len(dates) - 1)], dates[-1]
    years = max((end - start).days / 365.25, 1e-9)
    nifty = float(bclose.loc[end] / bclose.loc[start] - 1)
    wins = tr[tr.r > 0]
    stats = {
        "trades": len(tr), "per_year": len(tr) / years,
        "win_rate": float((tr.r > 0).mean()),
        "avg_r": float(tr.r.mean()),
        "avg_win_r": float(wins.r.mean()) if len(wins) else 0.0,
        "avg_loss_r": float(tr[tr.r <= 0].r.mean()) if (tr.r <= 0).any() else 0.0,
        "avg_days": float(tr.days.mean()),
        "exits": tr.exit_type.value_counts().to_dict(),
        "total": float(curve.iloc[-1] - 1),
        "cagr": float(curve.iloc[-1] ** (1 / years) - 1),
        "max_dd": float((curve / curve.cummax() - 1).min()),
        "nifty_total": nifty, "nifty_cagr": (1 + nifty) ** (1 / years) - 1,
        "start": start.date(), "end": end.date(),
    }
    missing = sorted({s for s, _, _ in members} - set(histories)) if members else []
    return {"trades": tr, "stats": stats, "missing_members": missing}
