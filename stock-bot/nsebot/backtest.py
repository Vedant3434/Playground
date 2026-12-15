"""Walk-forward backtest of the screener.

Every `hold_days` trading days it buys the top picks equally. Each position
exits at its stop-loss or target if one is hit first (gaps fill at the open),
otherwise at the end of the period. It's compared with holding the Nifty.

Survivorship bias: by default it uses today's index members, which leaves out
stocks that were dropped (often the losers). Pass a membership file to fix
that: a CSV with columns symbol,from,to (to empty = still a member)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from .paper import first_exit
from .screener import MIN_BARS, run_scan

ROUND_TRIP_COST = 0.0025  # brokerage + STT + charges + slippage, approx.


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


def backtest(histories: dict[str, pd.DataFrame], sectors: dict[str, str],
             bench: pd.DataFrame, cfg: dict, hold_days: int = 20,
             exits: bool = True, members=None) -> dict:
    dates = bench.index
    bclose = bench["Close"]
    periods, trades = [], []
    for i in range(MIN_BARS, len(dates) - hold_days, hold_days):
        d0, d1 = dates[i], dates[i + hold_days]
        allowed = members_on(members, d0) if members else None
        snap = {s: h.loc[:d0] for s, h in histories.items()
                if allowed is None or s in allowed}
        picks, _ = run_scan(snap, sectors, bclose.loc[:d0], cfg)
        rets = []
        for p in picks:
            h = histories[p.symbol]
            window = h.loc[d0:d1]
            if len(window) < 2:
                continue
            entry = float(window["Close"].iloc[0])
            hit = first_exit(window.iloc[1:], p.stop, p.target) if exits else None
            exit_px, why = (hit[1], hit[2]) if hit else (float(window["Close"].iloc[-1]), "time")
            r = exit_px / entry - 1 - ROUND_TRIP_COST
            rets.append(r)
            trades.append({"start": d0.date(), "symbol": p.symbol, "ret": r, "exit": why})
        periods.append({"start": d0.date(), "end": d1.date(),
                        "picks": ",".join(p.symbol for p in picks),
                        "strategy": float(np.mean(rets)) if rets else 0.0,
                        "nifty": float(bclose.loc[d1] / bclose.loc[d0] - 1)})
    df = pd.DataFrame(periods)
    if df.empty:
        return {"periods": df}
    years = (pd.Timestamp(df["end"].iloc[-1]) - pd.Timestamp(df["start"].iloc[0])).days / 365.25

    def stats(r: pd.Series) -> dict:
        curve = (1 + r).cumprod()
        return {"total": curve.iloc[-1] - 1,
                "cagr": curve.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan,
                "max_dd": float((curve / curve.cummax() - 1).min()),
                "win_rate": float((r > 0).mean())}

    t = pd.DataFrame(trades)
    trade_stats = {}
    if not t.empty:
        wins, losses = t[t.ret > 0].ret, t[t.ret <= 0].ret
        trade_stats = {"trades": len(t), "win_rate": float((t.ret > 0).mean()),
                       "avg_win": float(wins.mean()) if len(wins) else 0.0,
                       "avg_loss": float(losses.mean()) if len(losses) else 0.0,
                       "exits": t["exit"].str.split(" ").str[0].value_counts().to_dict()}
    missing = sorted({s for s, _, _ in members} - set(histories)) if members else []
    return {"periods": df, "trades": t, "trade_stats": trade_stats,
            "strategy": stats(df["strategy"]), "nifty": stats(df["nifty"]),
            "beat_nifty": float((df["strategy"] > df["nifty"]).mean()),
            "missing_members": missing}
