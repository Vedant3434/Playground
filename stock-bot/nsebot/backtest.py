"""Walk-forward backtest of the screener: every `hold_days` trading days, buy the
top picks equally and hold them, versus holding the Nifty.

Caveat: it uses today's index members, so stocks that dropped out of the index
(often losers) are missing. Treat results as optimistic."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .screener import MIN_BARS, run_scan

ROUND_TRIP_COST = 0.0025  # brokerage + STT + charges + slippage, approx.


def backtest(histories: dict[str, pd.DataFrame], sectors: dict[str, str],
             bench: pd.DataFrame, cfg: dict, hold_days: int = 20) -> dict:
    dates = bench.index
    bclose = bench["Close"]
    periods = []
    for i in range(MIN_BARS, len(dates) - hold_days, hold_days):
        d0, d1 = dates[i], dates[i + hold_days]
        snap = {s: h.loc[:d0] for s, h in histories.items()}
        picks, _ = run_scan(snap, sectors, bclose.loc[:d0], cfg)
        rets = []
        for p in picks:
            fwd = histories[p.symbol]["Close"].loc[d0:d1]
            if len(fwd) > 1:
                rets.append(fwd.iloc[-1] / fwd.iloc[0] - 1 - ROUND_TRIP_COST)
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

    return {"periods": df, "strategy": stats(df["strategy"]), "nifty": stats(df["nifty"]),
            "beat_nifty": float((df["strategy"] > df["nifty"]).mean())}
