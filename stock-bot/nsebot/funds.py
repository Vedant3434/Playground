"""Mutual funds and SIPs, priced from AMFI NAVs via api.mfapi.in.

Funds are stored in the same trade log as stocks, as MF<scheme code>
(for example MF122639), so P&L, XIRR and tax all include them."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import requests

from .portfolio import MF_PREFIX, Portfolio, is_mf

API = "https://api.mfapi.in/mf"


def search(query: str) -> list[dict]:
    r = requests.get(f"{API}/search", params={"q": query}, timeout=15)
    r.raise_for_status()
    return r.json()


def nav_history(code: str | int) -> tuple[str, pd.Series]:
    """(scheme name, NAV series indexed by date, oldest first)."""
    r = requests.get(f"{API}/{code}", timeout=20)
    r.raise_for_status()
    body = r.json()
    if not body.get("data"):
        raise ValueError(f"no NAV data for scheme {code}")
    s = pd.Series({pd.Timestamp(dt.datetime.strptime(d["date"], "%d-%m-%Y")): float(d["nav"])
                   for d in body["data"]}).sort_index()
    return body.get("meta", {}).get("scheme_name", str(code)), s


def nav_on_or_after(navs: pd.Series, day: dt.date) -> tuple[dt.date, float] | None:
    after = navs[navs.index >= pd.Timestamp(day)]
    return (after.index[0].date(), float(after.iloc[0])) if len(after) else None


def buy(pf: Portfolio, code: str, amount: float, day: dt.date | None = None,
        navs=None, name: str | None = None, note: str = "") -> tuple[dt.date, float, float]:
    """Record a lump-sum purchase of `amount` rupees. Returns (date, nav, units)."""
    if navs is None:
        name, navs = nav_history(code)
    hit = nav_on_or_after(navs, day or dt.date.today())
    if hit is None:
        hit = (navs.index[-1].date(), float(navs.iloc[-1]))
    d, nav = hit
    units = round(amount / nav, 3)
    pf.add("BUY", f"{MF_PREFIX}{code}", units, nav, date=d,
           note=note or (name or "")[:60], save=False)
    return d, nav, units


def record_sip(pf: Portfolio, code: str, amount: float, day_of_month: int,
               start: dt.date, end: dt.date | None = None, navs=None,
               name: str | None = None) -> list[tuple[dt.date, float, float]]:
    """Back-fill monthly SIP instalments from `start` to `end` (default today).
    Instalments already in the log are skipped, so re-running it just adds new months."""
    if navs is None:
        name, navs = nav_history(code)
    end = end or dt.date.today()
    sym = f"{MF_PREFIX}{code}"
    done = {t["note"] for t in pf.trades if t["symbol"] == sym}
    added = []
    y, m = start.year, start.month
    while True:
        d = dt.date(y, m, min(day_of_month, 28))
        if d > end:
            break
        tag = f"SIP {d:%Y-%m}"
        if d >= start and tag not in done:
            hit = nav_on_or_after(navs, d)
            if hit is None or hit[0] > end:
                break
            added.append(buy(pf, code, amount, d, navs=navs, name=name, note=tag))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    pf.save()
    return added


def latest_navs(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """NAV history shaped like stock OHLCV, for MF symbols in the portfolio."""
    out = {}
    for s in symbols:
        if not is_mf(s):
            continue
        try:
            _, navs = nav_history(s[len(MF_PREFIX):])
        except (requests.RequestException, ValueError):
            continue
        out[s] = pd.DataFrame({"Open": navs, "High": navs, "Low": navs,
                               "Close": navs, "Volume": 0})
    return out
