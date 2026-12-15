"""Zerodha: import a Console tradebook CSV, and sync holdings via Kite Connect.

Kite Connect needs KITE_API_KEY and KITE_API_SECRET (from developers.kite.trade).
Access tokens expire every morning, so you log in once a day in your browser."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

import requests

from .portfolio import Portfolio

API = "https://api.kite.trade"
TOKEN_FILE = Path(".kite_token")
NOTE_PREFIX = "zerodha:"
_SUFFIXES = ("-EQ", "-BE", "-BZ", "-SM", "-ST")


def _date(s: str) -> dt.date:
    s = s.strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date {s!r}")


def _symbol(s: str) -> str:
    s = s.strip().upper()
    for suf in _SUFFIXES:
        if s.endswith(suf):
            return s[: -len(suf)]
    return s


def read_tradebook(path: str | Path) -> list[dict]:
    """Parse a Zerodha Console tradebook (Reports > Tradebook > Equity) into
    one trade per order, with fills combined at their average price."""
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                for r in csv.DictReader(f)]
    need = {"symbol", "trade_date", "trade_type", "quantity", "price"}
    if rows and not need <= set(rows[0]):
        raise ValueError(f"not a Zerodha tradebook: missing columns "
                         f"{', '.join(sorted(need - set(rows[0])))}")
    orders: dict[str, dict] = {}
    for r in rows:
        if r.get("segment", "EQ").upper() not in ("EQ", ""):
            continue  # F&O, currency and commodity trades are not tracked here
        qty, price = float(r["quantity"]), float(r["price"])
        side = r["trade_type"].upper()
        key = r.get("order_id") or r.get("trade_id") or f"{r['trade_date']}|{r['symbol']}|{side}|{price}"
        o = orders.setdefault(key, {"id": key, "date": _date(r["trade_date"]),
                                    "time": r.get("order_execution_time", ""),
                                    "symbol": _symbol(r["symbol"]), "side": side,
                                    "qty": 0.0, "value": 0.0})
        o["qty"] += qty
        o["value"] += qty * price
    trades = [dict(o, price=round(o["value"] / o["qty"], 4)) for o in orders.values()]
    # Buys before sells on the same timestamp, so a same-day round trip replays cleanly.
    return sorted(trades, key=lambda o: (o["date"], o["time"], o["side"] != "BUY"))


def import_tradebook(pf: Portfolio, path: str | Path) -> dict:
    """Add tradebook trades to the portfolio. Re-importing the same or an
    overlapping file is safe: orders already imported are skipped."""
    seen = {t["note"] for t in pf.trades if t.get("note", "").startswith(NOTE_PREFIX)}
    added, skipped, errors = 0, 0, []
    for o in read_tradebook(path):
        note = f"{NOTE_PREFIX}{o['id']}"
        if note in seen:
            skipped += 1
            continue
        try:
            pf.add(o["side"], o["symbol"], o["qty"], o["price"], date=o["date"],
                   note=note, save=False)
            added += 1
        except ValueError as e:
            errors.append(f"{o['date']} {o['side']} {o['qty']:g} {o['symbol']}: {e}")
    pf.save()
    return {"added": added, "skipped": skipped, "errors": errors}


# ---------------- Kite Connect ----------------

class Kite:
    def __init__(self, api_key: str | None = None, access_token: str | None = None):
        self.api_key = api_key or os.getenv("KITE_API_KEY")
        if not self.api_key:
            raise ValueError("set KITE_API_KEY (from developers.kite.trade)")
        self.access_token = access_token or os.getenv("KITE_ACCESS_TOKEN") or load_token()

    def login_url(self) -> str:
        return f"https://kite.zerodha.com/connect/login?v=3&api_key={self.api_key}"

    def create_session(self, request_token: str, api_secret: str | None = None) -> str:
        secret = api_secret or os.getenv("KITE_API_SECRET")
        if not secret:
            raise ValueError("set KITE_API_SECRET")
        checksum = hashlib.sha256(f"{self.api_key}{request_token}{secret}".encode()).hexdigest()
        r = requests.post(f"{API}/session/token", timeout=20,
                          headers={"X-Kite-Version": "3"},
                          data={"api_key": self.api_key, "request_token": request_token,
                                "checksum": checksum})
        body = r.json()
        if r.status_code != 200 or body.get("status") != "success":
            raise ValueError(f"Kite login failed: {body.get('message', r.text[:200])}")
        self.access_token = body["data"]["access_token"]
        save_token(self.access_token)
        return self.access_token

    def _get(self, path: str):
        if not self.access_token:
            raise ValueError("no Kite access token: run `python -m nsebot kite login`")
        r = requests.get(f"{API}{path}", timeout=20, headers={
            "X-Kite-Version": "3",
            "Authorization": f"token {self.api_key}:{self.access_token}"})
        body = r.json()
        if r.status_code == 403:
            raise ValueError("Kite token expired (they reset every morning): "
                             "run `python -m nsebot kite login` again")
        if r.status_code != 200 or body.get("status") != "success":
            raise ValueError(f"Kite API error: {body.get('message', r.text[:200])}")
        return body["data"]

    def holdings(self) -> list[dict]:
        return self._get("/portfolio/holdings")


def save_token(token: str) -> None:
    TOKEN_FILE.write_text(json.dumps({"date": dt.date.today().isoformat(), "token": token}))
    TOKEN_FILE.chmod(0o600)


def load_token() -> str | None:
    if not TOKEN_FILE.exists():
        return None
    d = json.loads(TOKEN_FILE.read_text())
    return d["token"] if d.get("date") == dt.date.today().isoformat() else None


def reconcile(pf: Portfolio, holdings: list[dict], apply: bool = False) -> list[str]:
    """Compare Kite holdings with the local trade log. With apply=True, add
    adjustment trades so local quantities match Kite."""
    kite = {}
    for h in holdings:
        if h.get("exchange", "NSE") not in ("NSE", "BSE"):
            continue
        sym = _symbol(h["tradingsymbol"])
        qty = float(h.get("quantity", 0)) + float(h.get("t1_quantity", 0))
        if qty:
            kite[sym] = (qty, float(h.get("average_price") or 0), float(h.get("last_price") or 0))
    local = {s: pf.open_qty(s) for s in pf.symbols()}
    lines = []
    for sym in sorted(set(kite) | {s for s in local if not s.startswith("MF")}):
        kq, avg, ltp = kite.get(sym, (0.0, 0.0, 0.0))
        lq = local.get(sym, 0.0)
        if abs(kq - lq) < 1e-9:
            continue
        diff = kq - lq
        lines.append(f"{sym}: Kite {kq:g}, local {lq:g} -> "
                     f"{'add BUY' if diff > 0 else 'add SELL'} {abs(diff):g}")
        if apply:
            price = avg if diff > 0 else (ltp or avg)
            if price <= 0:
                lines[-1] += " (skipped: not in Kite, so no sale price - record the sell yourself)"
                continue
            pf.add("BUY" if diff > 0 else "SELL", sym, abs(diff), price,
                   note="kite-sync", save=False)
    if apply:
        pf.save()
    return lines
