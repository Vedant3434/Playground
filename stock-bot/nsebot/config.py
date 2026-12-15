"""Settings: defaults here, overridden by config.toml (if present)."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

DEFAULTS = {
    "scan": {
        "universe": "nifty100",
        "top_n": 5,
        "max_per_sector": 2,
        "min_turnover_cr": 10.0,     # 20-day avg daily traded value, ₹ crore
        "rsi_min": 45, "rsi_max": 75,
        "max_ext_above_50dma": 0.15,  # skip stocks >15% above their 50-DMA
        "weights": {                  # score weights (percentile ranks)
            "momentum_6m": 0.30,      # 6-month return, skipping the last month
            "rel_strength_3m": 0.20,  # 3-month return minus Nifty's
            "near_52w_high": 0.20,
            "volume_trend": 0.10,     # 20-day / 50-day average volume
            "low_volatility": 0.10,
            "macd": 0.10,
        },
        "fundamentals": False,        # also filter on PE/ROE/debt (slower)
        "max_pe": 80, "min_roe": 0.12, "max_de_pct": 100,
    },
    "risk": {
        "capital": 500000,            # ₹ used for position sizing
        "risk_per_trade": 0.01,       # lose at most 1% of capital if stop hits
        "stop_atr": 2.0, "target_atr": 4.0,
        "trail_atr": 3.0,             # trailing stop for holdings
        "max_position_weight": 0.20,
        "max_sector_weight": 0.40,
        "min_holdings_for_weight_alerts": 5,  # weight limits apply from this many stocks
    },
    "news": {"enabled": True, "claude": True},  # Claude needs ANTHROPIC_API_KEY
    "events": {"enabled": True, "days": 10},
    "market": {"vix": True, "fii_dii": True},
    "paper": {"enabled": True, "file": "paper.csv", "capital": 500000},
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
