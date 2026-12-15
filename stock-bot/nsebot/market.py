"""Market-wide signals: India VIX and FII/DII cash-market flows."""
from __future__ import annotations

import sys

import pandas as pd
import requests

VIX = "^INDIAVIX"
NSE = "https://www.nseindia.com"


def vix_line(vix: pd.DataFrame | None) -> str | None:
    if vix is None or vix.empty:
        return None
    c = vix["Close"].dropna()
    last = float(c.iloc[-1])
    chg = last / float(c.iloc[-6]) - 1 if len(c) > 6 else 0.0
    mood = ("calm" if last < 13 else "normal" if last < 18
            else "nervous - use smaller positions" if last < 24
            else "fearful - very wide swings likely")
    return f"India VIX {last:.1f} ({chg:+.0%} in a week): {mood}"


def fii_dii() -> list[dict] | None:
    """Latest provisional FII/DII net buying in the cash market (₹ crore).
    NSE blocks scripts sometimes; returns None then."""
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                      "Referer": f"{NSE}/reports/fii-dii"})
    try:
        s.get(NSE, timeout=10)  # sets the cookies the API wants
        r = s.get(f"{NSE}/api/fiidiiTradeReact", timeout=10)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as e:
        print(f"[market] FII/DII data unavailable ({e.__class__.__name__})", file=sys.stderr)
        return None


def flows_line(rows: list[dict] | None) -> str | None:
    if not rows:
        return None
    parts, date = [], ""
    for r in rows:
        cat = str(r.get("category", "")).upper()
        try:
            net = float(str(r.get("netValue", "")).replace(",", ""))
        except ValueError:
            continue
        label = "FII" if "FII" in cat or "FPI" in cat else "DII" if "DII" in cat else None
        if label:
            parts.append(f"{label} {'bought' if net >= 0 else 'sold'} ₹{abs(net):,.0f} cr")
            date = r.get("date", date)
    return f"Flows {date}: " + ", ".join(parts) if parts else None
