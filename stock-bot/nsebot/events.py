"""Upcoming corporate events (results, ex-dividend) and the NSE F&O ban list."""
from __future__ import annotations

import datetime as dt
import re
import sys

import requests

from .universe import to_yahoo

FO_BAN_CSV = "https://nsearchives.nseindia.com/content/fo/fo_secban.csv"


def parse_ban_csv(text: str) -> set[str]:
    out = set()
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit() and re.fullmatch(r"[A-Z0-9&\-]+", parts[-1]):
            out.add(parts[-1])
    return out


def fo_ban_list() -> set[str]:
    """Stocks in the F&O ban period (open interest over 95% of the limit):
    a sign of heavy speculation, and futures/options can't be added."""
    try:
        r = requests.get(FO_BAN_CSV, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        return parse_ban_csv(r.text)
    except requests.RequestException as e:
        print(f"[events] F&O ban list unavailable ({e.__class__.__name__})", file=sys.stderr)
        return set()


def _as_dates(v) -> list[dt.date]:
    vals = v if isinstance(v, (list, tuple)) else [v]
    out = []
    for x in vals:
        if isinstance(x, dt.datetime):
            out.append(x.date())
        elif isinstance(x, dt.date):
            out.append(x)
    return out


def corporate_events(symbols: list[str]) -> dict[str, dict[str, dt.date]]:
    """{symbol: {'results': date, 'ex_dividend': date}} from Yahoo's calendar."""
    import yfinance as yf

    out = {}
    for s in symbols:
        try:
            cal = yf.Ticker(to_yahoo(s)).calendar or {}
        except Exception as e:  # Yahoo is flaky; events are best-effort
            print(f"[events] {s}: {e.__class__.__name__}", file=sys.stderr)
            continue
        ev = {}
        if d := _as_dates(cal.get("Earnings Date")):
            ev["results"] = min(d)
        if d := _as_dates(cal.get("Ex-Dividend Date")):
            ev["ex_dividend"] = min(d)
        out[s] = ev
    return out


def event_warnings(symbol: str, events: dict, banned: set[str], days: int = 10,
                   today: dt.date | None = None) -> list[str]:
    today = today or dt.date.today()
    out = []
    ev = events.get(symbol, {})
    if (d := ev.get("results")) and 0 <= (d - today).days <= days:
        out.append(f"results due {d:%d %b} - price can gap either way; "
                   "consider waiting or buying half")
    if (d := ev.get("ex_dividend")) and 0 <= (d - today).days <= days:
        out.append(f"ex-dividend {d:%d %b} - price drops by the dividend that day")
    if symbol in banned:
        out.append("in F&O ban today - heavy speculation, expect volatility")
    return out
