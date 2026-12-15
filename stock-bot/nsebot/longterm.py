"""Weekly long-term ("core") ideas: good businesses at sensible prices, in a
long-term uptrend.

Two stages, because fundamentals cost one request per stock:
1. From price history (cheap): liquid, near or above the 200-DMA, which isn't
   falling, ranked by 12-month momentum; keep a shortlist.
2. Fundamentals for the shortlist: ROE, debt, earnings and revenue growth, PE.
   Pass the quality bar, then rank on quality, growth, value and momentum.

Fundamentals come from Yahoo Finance and are sometimes missing or stale for
Indian stocks; missing numbers are skipped, not guessed, and flagged."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import indicators as ind
from .screener import MIN_BARS, score


@dataclass
class CorePick:
    symbol: str
    sector: str
    close: float
    score: float
    zone_low: float
    zone_high: float
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    news: list[str] = field(default_factory=list)


# Scoring caps: growth off a tiny base and rock-bottom PEs would otherwise dominate the rank.
MAX_GROWTH = 1.0            # count at most +100% earnings / revenue growth
MAX_EARNINGS_YIELD = 1 / 8  # PE below 8 earns no extra value credit
# Industries whose profits swing with commodity prices or the economy (NSE industry names).
CYCLICAL = ("oil", "gas", "metal", "mining", "construction materials", "chemical",
            "shipping", "sugar", "fertiliser", "fertilizer")


def cheap_at_peak(sector: str, pe, earnings_growth) -> bool:
    """A low PE in a cyclical business, or right after an earnings jump, often marks
    peak profits rather than a bargain."""
    if pe is None or pd.isna(pe) or pe <= 0:
        return False
    cyclical = any(c in sector.lower() for c in CYCLICAL)
    jumped = earnings_growth is not None and pd.notna(earnings_growth) and earnings_growth > 0.5
    return (cyclical and pe < 12) or (pe < 8 and jumped)


def price_features(df: pd.DataFrame) -> dict | None:
    if len(df) < MIN_BARS:
        return None
    c, v = df["Close"], df["Volume"]
    d50, d200 = ind.sma(c, 50), ind.sma(c, 200)
    return {"close": float(c.iloc[-1]), "dma50": float(d50.iloc[-1]),
            "dma200": float(d200.iloc[-1]),
            "dma200_slope": float(d200.iloc[-1] / d200.iloc[-21] - 1),
            "momentum_12m": float(c.iloc[-22] / c.iloc[-253] - 1) if len(c) > 253
            else float(c.iloc[-22] / c.iloc[0] - 1),
            "turnover_cr": float((c * v).iloc[-20:].mean() / 1e7),
            "off_high": float(c.iloc[-1] / df["High"].iloc[-252:].max() - 1)}


def price_shortlist(histories: dict[str, pd.DataFrame], cfg: dict) -> pd.DataFrame:
    k = cfg["core"]
    rows = {s: f for s, df in histories.items() if (f := price_features(df))}
    t = pd.DataFrame.from_dict(rows, orient="index")
    if t.empty:
        return t
    t = t[(t["turnover_cr"] >= k["min_turnover_cr"])
          & (t["close"] >= t["dma200"] * (1 - k["max_below_200dma"]))
          & (t["dma200_slope"] > -0.01)]
    return t.sort_values("momentum_12m", ascending=False).head(k["shortlist"])


def quality_ok(f: dict, sector: str, cfg: dict) -> tuple[bool, str]:
    k = cfg["core"]
    financial = "financ" in sector.lower() or "bank" in sector.lower()
    if f.get("roe") is not None and f["roe"] < k["min_roe"]:
        return False, f"ROE {f['roe']:.0%}"
    if not financial and f.get("de") is not None and f["de"] > k["max_de_pct"]:
        return False, f"debt/equity {f['de'] / 100:.1f}"
    if f.get("pe") is not None and (f["pe"] <= 0 or f["pe"] > k["max_pe"]):
        return False, f"PE {f['pe']:.0f}"
    for key, label in (("earnings_growth", "earnings"), ("revenue_growth", "revenue")):
        if f.get(key) is not None and f[key] < k["min_growth"]:
            return False, f"{label} {f[key]:+.0%}"
    if all(f.get(x) is None for x in ("roe", "pe", "earnings_growth")):
        return False, "no fundamentals data"
    return True, ""


def buy_zone(r: pd.Series) -> tuple[float, float]:
    """Accumulate between the nearest support (50- or 200-DMA) and ~2% above today."""
    support = r.dma50 if r.close > r.dma50 else r.dma200
    low = min(support, r.close)
    return round(low, 0), round(r.close * 1.02, 0)


def run_core_scan(histories: dict[str, pd.DataFrame], sectors: dict[str, str], cfg: dict,
                  fundamentals_fn) -> tuple[list[CorePick], dict]:
    k = cfg["core"]
    short = price_shortlist(histories, cfg)
    info = {"scanned": len(histories), "shortlist": len(short), "passed": 0, "missing": 0}
    if short.empty:
        return [], info
    funds = fundamentals_fn(list(short.index))
    rows = []
    for sym, r in short.iterrows():
        f = funds.get(sym)
        if not f:
            info["missing"] += 1
            continue
        ok, _ = quality_ok(f, sectors.get(sym, "Unknown"), cfg)
        if ok:
            pe = f.get("pe")
            eg, rg = f.get("earnings_growth"), f.get("revenue_growth")
            rows.append({**r.to_dict(), "symbol": sym, "roe": f.get("roe"),
                         "margin": f.get("margin"), "earnings_growth": eg,
                         "revenue_growth": rg, "pe": pe,
                         "eg_score": min(eg, MAX_GROWTH) if eg is not None else np.nan,
                         "rg_score": min(rg, MAX_GROWTH) if rg is not None else np.nan,
                         "earnings_yield": min(1 / pe, MAX_EARNINGS_YIELD) if pe else np.nan})
    if not rows:
        return [], info
    t = pd.DataFrame(rows).set_index("symbol").apply(pd.to_numeric, errors="coerce")
    info["passed"] = len(t)
    w = k["weights"]
    parts = {"quality": score(t, {"roe": 0.6, "margin": 0.4}),
             "growth": score(t, {"eg_score": 0.5, "rg_score": 0.5}),
             "value": score(t, {"earnings_yield": 1.0}),
             "momentum": score(t, {"momentum_12m": 1.0})}
    t["score"] = sum(parts[n].fillna(50) * w[n] for n in w) / sum(w.values())
    t = t.sort_values("score", ascending=False)
    picks, per_sector = [], {}
    for sym, r in t.iterrows():
        sec = sectors.get(sym, "Unknown")
        if len(picks) >= k["top_n"]:
            break
        if per_sector.get(sec, 0) >= k["max_per_sector"]:
            continue
        reasons = []
        if pd.notna(r.roe):
            reasons.append(f"ROE {r.roe:.0%}")
        if pd.notna(r.earnings_growth):
            reasons.append(f"earnings {r.earnings_growth:+.0%} y/y"
                           + (" (low base)" if r.earnings_growth > MAX_GROWTH else ""))
        if pd.notna(r.revenue_growth):
            reasons.append(f"revenue {r.revenue_growth:+.0%}")
        if pd.notna(r.pe):
            reasons.append(f"PE {r.pe:.0f}")
        reasons.append(f"12m momentum {r.momentum_12m:+.0%}")
        warnings = []
        missing = [n for n in ("roe", "earnings_growth", "pe") if pd.isna(r[n])]
        if missing:
            warnings.append(f"Yahoo has no {', '.join(missing)} data - check it yourself")
        if pd.notna(r.earnings_growth) and r.earnings_growth > MAX_GROWTH:
            warnings.append("earnings jump is off a low base - check profits are steady "
                            "over several years, not one good quarter")
        if cheap_at_peak(sec, r.pe, r.earnings_growth):
            warnings.append(f"PE {r.pe:.0f} looks cheap, but in a cyclical business profits "
                            "may be at a peak - check the last 5-10 years before buying")
        if r.close > r.dma200 * 1.25:
            warnings.append(f"{r.close / r.dma200 - 1:.0%} above its 200-DMA - "
                            "better to buy in parts or wait for a dip")
        lo, hi = buy_zone(r)
        picks.append(CorePick(sym, sec, round(r.close, 2), round(float(r.score), 1),
                              lo, hi, reasons, warnings))
        per_sector[sec] = per_sector.get(sec, 0) + 1
    return picks, info
