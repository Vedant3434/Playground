"""Market data from Yahoo Finance (via yfinance), with a same-day disk cache."""
from __future__ import annotations

import datetime as dt
import hashlib
import pickle
import sys
from pathlib import Path

import pandas as pd

from .universe import to_yahoo

CACHE_DIR = Path(".cache")
FIELDS = ["Open", "High", "Low", "Close", "Volume"]


def _download(symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    tickers = [to_yahoo(s) for s in symbols]
    raw = yf.download(tickers, period=period, interval="1d", group_by="ticker",
                      auto_adjust=True, progress=False, threads=True)
    out: dict[str, pd.DataFrame] = {}
    for sym, tk in zip(symbols, tickers):
        try:
            df = raw[tk] if isinstance(raw.columns, pd.MultiIndex) else raw
        except KeyError:
            continue
        df = df[[c for c in FIELDS if c in df.columns]].dropna(subset=["Close"])
        if not df.empty:
            df.index = pd.to_datetime(df.index).tz_localize(None)
            out[sym] = df
    missing = set(symbols) - set(out)
    if missing:
        print(f"[data] no data for: {', '.join(sorted(missing))}", file=sys.stderr)
    return out


def fetch_history(symbols: list[str], period: str = "2y",
                  use_cache: bool = True) -> dict[str, pd.DataFrame]:
    """Daily OHLCV per symbol (NSE symbols, e.g. 'RELIANCE', or '^NSEI')."""
    digest = hashlib.sha1(",".join(sorted(symbols)).encode()).hexdigest()[:12]
    key = f"{dt.date.today()}_{period}_{digest}.pkl"
    path = CACHE_DIR / key
    if use_cache and path.exists():
        return pickle.loads(path.read_bytes())
    data = _download(symbols, period)
    if use_cache and data:
        CACHE_DIR.mkdir(exist_ok=True)
        for old in CACHE_DIR.glob("*.pkl"):
            if not old.name.startswith(str(dt.date.today())):
                old.unlink()
        path.write_bytes(pickle.dumps(data))
    return data


def fetch_fundamentals(symbols: list[str]) -> dict[str, dict]:
    """A few fundamentals per symbol (slow: one request each, so use on a shortlist)."""
    import yfinance as yf

    out = {}
    for s in symbols:
        try:
            info = yf.Ticker(to_yahoo(s)).info
        except Exception as e:  # network / parsing errors from Yahoo
            print(f"[data] fundamentals failed for {s}: {e}", file=sys.stderr)
            continue
        out[s] = {
            "pe": info.get("trailingPE"),
            "roe": info.get("returnOnEquity"),
            "de": info.get("debtToEquity"),  # Yahoo reports this in percent
            "earnings_growth": info.get("earningsGrowth"),   # latest quarter, year on year
            "revenue_growth": info.get("revenueGrowth"),
            "margin": info.get("profitMargins"),
            "mcap_cr": (info.get("marketCap") or 0) / 1e7,
        }
    return out
