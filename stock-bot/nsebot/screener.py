"""Daily screen: filter for healthy uptrends, rank by a multi-factor score,
then size each pick with an ATR stop-loss and target."""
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


def compute_features(df: pd.DataFrame, bench_close: pd.Series | None) -> dict | None:
    """Features from the last bar of `df`. None if history is too short."""
    if len(df) < MIN_BARS:
        return None
    c, v = df["Close"], df["Volume"]
    close = float(c.iloc[-1])
    dma50, dma200 = ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    atr = ind.atr(df).iloc[-1]
    ret = lambda n, skip=0: c.iloc[-1 - skip] / c.iloc[-1 - n] - 1  # noqa: E731
    rel = np.nan
    if bench_close is not None:
        b = bench_close.reindex(c.index).ffill()
        if b.iloc[-64:].notna().all():
            rel = ret(63) - (b.iloc[-1] / b.iloc[-64] - 1)
    return {
        "close": close,
        "dma50": dma50,
        "dma200": dma200,
        "dma200_slope": dma200 / ind.sma(c, 200).iloc[-21] - 1,
        "rsi": ind.rsi(c).iloc[-1],
        "atr": atr,
        "atr_pct": atr / close,
        "turnover_cr": float((c * v).iloc[-20:].mean() / 1e7),
        "momentum_6m": ret(126, skip=21),
        "ret_1m": ret(21),
        "rel_strength_3m": rel,
        "near_52w_high": close / df["High"].iloc[-252:].max(),
        "volume_trend": v.iloc[-20:].mean() / max(v.iloc[-50:].mean(), 1),
        "low_volatility": -(c.pct_change().iloc[-60:].std() * np.sqrt(252)),
        "macd": ind.macd_hist(c).iloc[-1] / close,
    }


def build_table(histories: dict[str, pd.DataFrame], bench_close) -> pd.DataFrame:
    rows = {s: f for s, df in histories.items()
            if (f := compute_features(df, bench_close)) is not None}
    return pd.DataFrame.from_dict(rows, orient="index")


def apply_filters(t: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    if t.empty:
        return t
    s = cfg["scan"]
    mask = (
        (t["close"] > t["dma200"]) & (t["dma50"] > t["dma200"])
        & (t["dma200_slope"] > 0)
        & t["rsi"].between(s["rsi_min"], s["rsi_max"])
        & (t["close"] / t["dma50"] - 1 <= s["max_ext_above_50dma"])
        & (t["turnover_cr"] >= s["min_turnover_cr"])
    )
    return t[mask]


def score(t: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Weighted average of percentile ranks (0-100). Missing factors are skipped."""
    total = pd.Series(0.0, index=t.index)
    wsum = pd.Series(0.0, index=t.index)
    for col, w in weights.items():
        r = t[col].rank(pct=True)
        total += r.fillna(0) * w
        wsum += r.notna() * w
    return (100 * total / wsum.replace(0, np.nan)).round(1)


def fundamentals_ok(f: dict, sector: str, cfg: dict) -> tuple[bool, str]:
    s = cfg["scan"]
    pe, roe, de = f.get("pe"), f.get("roe"), f.get("de")
    if pe is not None and (pe <= 0 or pe > s["max_pe"]):
        return False, f"PE {pe:.0f}"
    if roe is not None and roe < s["min_roe"]:
        return False, f"ROE {roe:.0%}"
    if de is not None and sector != "Financials" and de > s["max_de_pct"]:
        return False, f"D/E {de / 100:.1f}"
    return True, ""


def _reasons(r: pd.Series) -> list[str]:
    out = [f"6m momentum {r.momentum_6m:+.0%}"]
    if pd.notna(r.rel_strength_3m):
        out.append(f"{r.rel_strength_3m:+.0%} vs Nifty (3m)")
    out.append(f"{1 - r.near_52w_high:.0%} below 52w high")
    out.append(f"RSI {r.rsi:.0f}")
    if r.volume_trend > 1.2:
        out.append(f"volume up {r.volume_trend - 1:.0%}")
    return out


def run_scan(histories: dict[str, pd.DataFrame], sectors: dict[str, str],
             bench_close: pd.Series | None, cfg: dict,
             fundamentals_fn=None) -> tuple[list[Pick], pd.DataFrame]:
    """Returns (top picks, full scored table of stocks passing the filters)."""
    s, risk = cfg["scan"], cfg["risk"]
    table = apply_filters(build_table(histories, bench_close), cfg)
    if table.empty:
        return [], table
    table = table.assign(score=score(table, s["weights"]))
    table = table.sort_values("score", ascending=False)
    table["sector"] = [sectors.get(x, "Unknown") for x in table.index]

    funds = {}
    if s.get("fundamentals") and fundamentals_fn:
        funds = fundamentals_fn(list(table.index[: s["top_n"] * 4]))

    picks: list[Pick] = []
    per_sector: dict[str, int] = {}
    for sym, r in table.iterrows():
        if len(picks) >= s["top_n"]:
            break
        if per_sector.get(r.sector, 0) >= s["max_per_sector"]:
            continue
        reasons = _reasons(r)
        if funds:
            if sym not in funds:
                continue
            ok, why = fundamentals_ok(funds[sym], r.sector, cfg)
            if not ok:
                continue
            f = funds[sym]
            if f.get("pe"):
                reasons.append(f"PE {f['pe']:.0f}")
            if f.get("roe"):
                reasons.append(f"ROE {f['roe']:.0%}")
        stop = r.close - risk["stop_atr"] * r.atr
        target = r.close + risk["target_atr"] * r.atr
        risk_amt = risk["capital"] * risk["risk_per_trade"]
        qty = int(min(risk_amt / max(r.close - stop, 1e-9),
                      risk["capital"] * risk["max_position_weight"] / r.close))
        picks.append(Pick(sym, r.sector, round(r.close, 2), float(r.score),
                          round(stop, 2), round(target, 2), qty, reasons))
        per_sector[r.sector] = per_sector.get(r.sector, 0) + 1
    return picks, table


def market_regime(bench_close: pd.Series | None, extra: list[str | None] = ()) -> str:
    """One-line read of the Nifty trend, to warn when buying into a falling market."""
    if bench_close is None or len(bench_close) < 200:
        return "Nifty trend: unknown"
    c = bench_close.dropna()
    last, d50, d200 = c.iloc[-1], ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    if last > d50 > d200:
        state = "UPTREND (above 50 & 200 DMA) - conditions favour buying"
    elif last < d50 < d200:
        state = "DOWNTREND (below 50 & 200 DMA) - consider smaller positions or cash"
    else:
        state = "MIXED - be selective"
    return "\n".join([f"Nifty {last:,.0f}: {state}", *[x for x in extra if x]])
