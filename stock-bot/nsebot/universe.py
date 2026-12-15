"""Stock universes: built-in Nifty 100 list, live NSE index lists, or your own CSV."""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import requests

# Built-in fallback (approximate Nifty 100, late 2025). Index membership changes
# twice a year; the live NSE list is tried first and this is used only if it fails.
NIFTY100: dict[str, str] = {
    # Financials
    "HDFCBANK": "Financials", "ICICIBANK": "Financials", "SBIN": "Financials",
    "KOTAKBANK": "Financials", "AXISBANK": "Financials", "BAJFINANCE": "Financials",
    "BAJAJFINSV": "Financials", "HDFCLIFE": "Financials", "SBILIFE": "Financials",
    "SHRIRAMFIN": "Financials", "JIOFIN": "Financials", "BANKBARODA": "Financials",
    "CANBK": "Financials", "PNB": "Financials", "CHOLAFIN": "Financials",
    "ICICIGI": "Financials", "PFC": "Financials", "RECLTD": "Financials",
    "IRFC": "Financials", "LICI": "Financials", "BAJAJHLDNG": "Financials",
    # IT
    "TCS": "IT", "INFY": "IT", "HCLTECH": "IT", "WIPRO": "IT", "TECHM": "IT",
    "LTIM": "IT", "NAUKRI": "IT",
    # Energy / Utilities
    "RELIANCE": "Energy", "ONGC": "Energy", "BPCL": "Energy", "IOC": "Energy",
    "GAIL": "Energy", "COALINDIA": "Energy", "NTPC": "Utilities",
    "POWERGRID": "Utilities", "TATAPOWER": "Utilities", "ADANIGREEN": "Utilities",
    "ADANIPOWER": "Utilities",
    # Consumer
    "HINDUNILVR": "FMCG", "ITC": "FMCG", "NESTLEIND": "FMCG", "BRITANNIA": "FMCG",
    "TATACONSUM": "FMCG", "DABUR": "FMCG", "GODREJCP": "FMCG", "VBL": "FMCG",
    "UNITDSPR": "FMCG", "TITAN": "Consumer", "TRENT": "Consumer",
    "DMART": "Consumer", "ETERNAL": "Consumer", "ASIANPAINT": "Consumer",
    "PIDILITIND": "Consumer", "HAVELLS": "Consumer", "INDHOTEL": "Consumer",
    # Auto
    "MARUTI": "Auto", "M&M": "Auto", "TMPV": "Auto", "BAJAJ-AUTO": "Auto",
    "EICHERMOT": "Auto", "TVSMOTOR": "Auto", "HYUNDAI": "Auto",
    "MOTHERSON": "Auto", "BOSCHLTD": "Auto",
    # Healthcare
    "SUNPHARMA": "Healthcare", "CIPLA": "Healthcare", "DRREDDY": "Healthcare",
    "DIVISLAB": "Healthcare", "APOLLOHOSP": "Healthcare", "MAXHEALTH": "Healthcare",
    "TORNTPHARM": "Healthcare", "ZYDUSLIFE": "Healthcare",
    # Metals / Materials
    "TATASTEEL": "Metals", "JSWSTEEL": "Metals", "HINDALCO": "Metals",
    "VEDL": "Metals", "JINDALSTEL": "Metals", "HINDZINC": "Metals",
    "ULTRACEMCO": "Materials", "GRASIM": "Materials", "AMBUJACEM": "Materials",
    "SHREECEM": "Materials",
    # Industrials / Infra
    "LT": "Industrials", "BEL": "Industrials", "HAL": "Industrials",
    "ABB": "Industrials", "SIEMENS": "Industrials", "CGPOWER": "Industrials",
    "SOLARINDS": "Industrials", "ADANIENT": "Industrials",
    "ADANIPORTS": "Industrials", "INDIGO": "Industrials",
    # Telecom / Realty
    "BHARTIARTL": "Telecom", "DLF": "Realty", "LODHA": "Realty",
}

NSE_INDEX_CSV = {
    "nifty50": "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
    "nifty100": "https://archives.nseindia.com/content/indices/ind_nifty100list.csv",
    "nifty200": "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
    "nifty500": "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
    "midcap150": "https://archives.nseindia.com/content/indices/ind_niftymidcap150list.csv",
}

BENCHMARK = "^NSEI"  # Nifty 50 on Yahoo Finance


def to_yahoo(symbol: str) -> str:
    return symbol if symbol.startswith("^") or "." in symbol else f"{symbol}.NS"


_NAMES: dict[str, str] = {}


def company_name(symbol: str) -> str | None:
    """Company name from the last NSE list loaded (None if unknown)."""
    return _NAMES.get(symbol.upper())


def _parse_csv(text: str) -> dict[str, str]:
    rows = csv.DictReader(io.StringIO(text))
    out = {}
    for r in rows:
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        sym = r.get("symbol")
        if sym:
            out[sym.upper()] = r.get("industry") or r.get("sector") or "Unknown"
            if r.get("company name"):
                _NAMES[sym.upper()] = r["company name"]
    return out


def load_universe(name: str = "nifty100") -> dict[str, str]:
    """Return {symbol: sector}. `name` is an index key, or `file:<path.csv>`
    (columns: Symbol[,Sector]) for a custom watchlist."""
    if name.startswith("file:"):
        return _parse_csv(Path(name[5:]).read_text())
    if name == "builtin":
        return dict(NIFTY100)
    url = NSE_INDEX_CSV.get(name)
    if url is None:
        raise ValueError(f"Unknown universe {name!r}; choose from "
                         f"{sorted(NSE_INDEX_CSV)}, 'builtin' or 'file:<path>'")
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        parsed = _parse_csv(resp.text)
        if len(parsed) >= 40:
            return parsed
    except requests.RequestException as e:
        print(f"[universe] NSE list unavailable ({e.__class__.__name__}); "
              "using built-in Nifty 100", file=sys.stderr)
    return dict(NIFTY100)
