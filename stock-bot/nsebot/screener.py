"""Short-term trades: only unusually strong breakout setups.

A stock qualifies when, on the same day, it
  - closes at a new 52-week high, breaking out of a tight base (quiet trading range),
  - on at least 2x its normal volume,
  - is in the top 10% of the universe for strength against the Nifty (3 months),
  - is in an uptrend (price > 50-DMA > 200-DMA) and liquid enough to trade,
and the market itself is in an uptrend with India VIX calm. Each trade plans a
stop 1.5 ATR below entry and a target 3x that distance above (3:1 reward:risk).
Most days nothing qualifies, and that's intended."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import indicators as ind

MIN_BARS = 260  # ~1 year of trading days needed for 200-DMA and 52-week high


@dataclass
class Pick:
    symbol: str
    sector: str
    close: float
    score: float
    stop: float
    target: float
    qty: int
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    news: list[str] = field(default_factory=list)


def signal_frame(df: pd.DataFrame, bench_close: pd.Series | None, cfg: dict) -> pd.DataFrame:
    """Per-day trade-setup measurements for one stock (all dates, not just the last)."""
    t = cfg["trade"]
    c, h, lo, v = df["Close"], df["High"], df["Low"], df["Volume"]
    base = t["base_days"]
    prior_high = h.shift(1).rolling(251, min_periods=200).max()
    base_hi = h.shift(1).rolling(base, min_periods=base).max()
    base_lo = lo.shift(1).rolling(base, min_periods=base).min()
    out = pd.DataFrame({
        "close": c,
        "dma50": ind.sma(c, 50),
        "dma200": ind.sma(c, 200),
        "atr": ind.atr(df),
        "vol_ratio": v / v.shift(1).rolling(50, min_periods=50).mean(),
        "base_range": base_hi / base_lo - 1,
        "base_low": base_lo,
        "turnover_cr": (c * v).rolling(20, min_periods=20).mean() / 1e7,
        "ret_3m": c / c.shift(63) - 1,
    })
    out["breakout"] = c > prior_high
    out["atr_pct"] = out["atr"] / c
    if bench_close is not None:
        b = bench_close.reindex(c.index).ffill()
        out["rel_3m"] = out["ret_3m"] - (b / b.shift(63) - 1)
    else:
        out["rel_3m"] = out["ret_3m"]
    return out


def setup_mask(f: pd.DataFrame, cfg: dict) -> pd.Series:
    """Rows of a signal frame (or a cross-section of them) that are valid setups,
    before the cross-sectional strength rank."""
    t = cfg["trade"]
    return (f["breakout"].fillna(False).astype(bool)
            & (f["vol_ratio"] >= t["min_volume_ratio"])
            & (f["base_range"] <= t["max_base_range"])
            & (f["close"] > f["dma50"]) & (f["dma50"] > f["dma200"])
            & (f["turnover_cr"] >= t["min_turnover_cr"])
            & (f["atr_pct"] <= t["max_atr_pct"]))


def market_ok(bench_close: pd.Series | None, vix: float | None, cfg: dict) -> tuple[bool, str]:
    """Trades are only taken when the Nifty is in an uptrend and VIX is calm."""
    if bench_close is None or len(bench_close.dropna()) < 200:
        return True, ""
    c = bench_close.dropna()
    last, d50, d200 = c.iloc[-1], ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    if not last > d50 > d200:
        return False, "the Nifty isn't in a clear uptrend"
    if vix is not None and vix > cfg["trade"]["max_vix"]:
        return False, f"India VIX is {vix:.1f}, above {cfg['trade']['max_vix']}"
    return True, ""


def plan(close: float, atr: float, cfg: dict) -> tuple[float, float, int]:
    """(stop, target, quantity) for a trade entered at `close`."""
    t, risk = cfg["trade"], cfg["risk"]
    stop = close - t["stop_atr"] * atr
    target = close + t["reward_risk"] * (close - stop)
    qty = int(min(risk["capital"] * risk["risk_per_trade"] / max(close - stop, 1e-9),
                  risk["capital"] * risk["max_position_weight"] / close))
    return round(stop, 2), round(target, 2), qty


def run_trade_scan(histories: dict[str, pd.DataFrame], sectors: dict[str, str],
                   bench_close: pd.Series | None, cfg: dict,
                   vix: float | None = None) -> tuple[list[Pick], dict]:
    """Today's trade setups. Returns (picks, info) where info explains the result."""
    rows = {}
    for sym, df in histories.items():
        if len(df) >= MIN_BARS:
            rows[sym] = signal_frame(df, bench_close, cfg).iloc[-1]
    info = {"scanned": len(rows), "setups": 0, "market_ok": True, "why_not": ""}
    if not rows:
        return [], info
    table = pd.DataFrame(rows).T.apply(pd.to_numeric, errors="coerce")
    table["breakout"] = table["breakout"].astype(bool)
    table["rs_pct"] = table["rel_3m"].rank(pct=True)
    table["rs_rank"] = table["rel_3m"].rank(ascending=False, method="min")
    ok, why = market_ok(bench_close, vix, cfg)
    info["market_ok"], info["why_not"] = ok, why
    cand = table[setup_mask(table, cfg) & (table["rs_pct"] >= cfg["trade"]["min_rs_pct"])]
    info["setups"] = len(cand)
    if not ok:
        return [], info
    cand = cand.sort_values(["vol_ratio", "rs_pct"], ascending=False)
    picks = []
    for sym, r in cand.head(cfg["trade"]["max_trades"]).iterrows():
        stop, target, qty = plan(float(r.close), float(r.atr), cfg)
        reasons = [f"new 52-week high out of a {r.base_range:.0%} range",
                   f"volume {r.vol_ratio:.1f}x normal",
                   f"{r.rel_3m:+.0%} vs Nifty (3m), #{int(r.rs_rank)} of {len(table)} stocks"]
        picks.append(Pick(sym, sectors.get(sym, "Unknown"), round(float(r.close), 2),
                          round(float(r.rs_pct) * 100, 1), stop, target, qty, reasons))
    return picks, info


def score(t: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Weighted average of percentile ranks (0-100). Missing factors are skipped."""
    total = pd.Series(0.0, index=t.index)
    wsum = pd.Series(0.0, index=t.index)
    for col, w in weights.items():
        r = t[col].rank(pct=True)
        total += r.fillna(0) * w
        wsum += r.notna() * w
    return (100 * total / wsum.replace(0, np.nan)).round(1)


def market_regime(bench_close: pd.Series | None, extra: list[str | None] = ()) -> str:
    """One-line read of the Nifty trend, to warn when buying into a falling market."""
    if bench_close is None or len(bench_close) < 200:
        return "\n".join(["Nifty trend: unknown", *[x for x in extra if x]])
    c = bench_close.dropna()
    last, d50, d200 = c.iloc[-1], ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    if last > d50 > d200:
        state = "UPTREND (above 50 & 200 DMA)"
    elif last < d50 < d200:
        state = "DOWNTREND (below 50 & 200 DMA) - a time for patience"
    else:
        state = "MIXED - be selective"
    return "\n".join([f"Nifty {last:,.0f}: {state}", *[x for x in extra if x]])
