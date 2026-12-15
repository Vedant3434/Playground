"""Settings: defaults here, overridden by config.toml (if present)."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

DEFAULTS = {
    "universe": "nifty500",           # nifty50|nifty100|nifty200|nifty500|midcap150|builtin|file:x.csv
    "core": {                         # weekly long-term ideas
        "top_n": 5,
        "max_per_sector": 2,
        "weekday": 0,                 # 0 = Monday; runs on the first daily run of each week
        "shortlist": 100,             # best 12m momentum names sent for fundamentals
        "min_turnover_cr": 5.0,       # 20-day avg daily traded value, ₹ crore
        "max_below_200dma": 0.10,     # allow up to 10% below the 200-DMA (buying dips)
        "min_roe": 0.15,
        "max_de_pct": 50,             # debt/equity 0.5 (banks and NBFCs exempt)
        "max_pe": 60,
        "min_growth": 0.0,            # earnings and revenue growth not negative
        "weights": {"quality": 0.35, "growth": 0.25, "value": 0.20, "momentum": 0.20},
    },
    "trade": {                        # short-term: only strong breakout setups
        "max_trades": 2,
        "base_days": 30,              # length of the quiet range before the breakout
        "max_base_range": 0.15,       # that range is at most 15% high-to-low
        "min_volume_ratio": 2.0,      # breakout day volume vs 50-day average
        "min_rs_pct": 0.90,           # top 10% for 3-month strength vs Nifty
        "min_turnover_cr": 10.0,
        "max_atr_pct": 0.04,          # skip very jumpy stocks
        "max_vix": 18.0,              # no new trades when India VIX is above this
        "stop_atr": 1.5,              # stop 1.5 ATR below entry
        "reward_risk": 3.0,           # target 3x the risk above entry
        "max_hold_days": 40,          # backtest: give up after ~2 months
    },
    "risk": {
        "capital": 500000,            # ₹ used for trade position sizing
        "risk_per_trade": 0.01,       # lose at most 1% of capital if a trade's stop hits
        "trail_atr": 3.0,             # trailing stop for trade holdings
        "max_position_weight": 0.20,
        "max_sector_weight": 0.40,
        "min_holdings_for_weight_alerts": 5,  # weight limits apply from this many stocks
        "core_review_drawdown": 0.30,  # flag a core holding 30% below its 52-week high
    },
    "news": {"enabled": True, "claude": True},  # Claude needs ANTHROPIC_API_KEY
    "events": {"enabled": True, "days": 10},
    "market": {"vix": True, "fii_dii": True},
    "paper": {"enabled": True, "file": "paper_trades.csv", "capital": 500000},
}


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load_config(path: str | Path = "config.toml") -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    p = Path(path)
    if p.exists():
        with p.open("rb") as f:
            _merge(cfg, tomllib.load(f))
    return cfg
