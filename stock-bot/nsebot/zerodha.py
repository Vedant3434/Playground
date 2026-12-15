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


# ---------------- Console holdings statement (.xlsx) ----------------

HOLDINGS_NOTE = "zerodha-holdings"  # buy dates unknown: Console holdings carry none


def _sheet_rows(df) -> tuple[dt.date | None, list[dict]]:
    """Statement date and table rows of one sheet of a Console holdings export."""
    as_on, header_at = None, None
    for i, row in df.iterrows():
        cells = [str(c).strip() for c in row if str(c) != "nan"]
        for c in cells:
            if "as on" in c.lower():
                try:
                    as_on = _date(c.lower().split("as on")[1])
                except ValueError:
                    pass
        if "Symbol" in cells and "ISIN" in cells:
            header_at = i
            break
    if header_at is None:
        return as_on, []
    header = [str(c).strip() for c in df.iloc[header_at]]
    out = []
    for _, row in df.iloc[header_at + 1:].iterrows():
        r = {h: v for h, v in zip(header, row) if h != "nan"}
        if str(r.get("Symbol", "nan")) == "nan":
            continue
        out.append(r)
    return as_on, out


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def read_holdings(path: str | Path) -> dict:
    """Parse a Zerodha Console holdings export (Portfolio > Holdings > Download)."""
    import pandas as pd

    sheets = pd.read_excel(path, sheet_name=None, header=None)
    result = {"date": None, "equity": [], "funds": []}
    for name, df in sheets.items():
        kind = name.strip().lower()
        if kind not in ("equity", "mutual funds"):
            continue  # "Combined" repeats the other two
        as_on, rows = _sheet_rows(df)
        result["date"] = result["date"] or as_on
        for r in rows:
            item = {"name": str(r["Symbol"]).strip(), "isin": str(r.get("ISIN", "")).strip(),
                    "qty": _num(r.get("Quantity Available")) + _num(r.get("Quantity Discrepant"))
                    + _num(r.get("Quantity Pledged (Margin)")) + _num(r.get("Quantity Pledged (Loan)")),
                    "long_term": _num(r.get("Quantity Long Term")),
                    "avg": _num(r.get("Average Price")),
                    "close": _num(r.get("Previous Closing Price"))}
            if item["qty"] > 0:
                result["equity" if kind == "equity" else "funds"].append(item)
    if not result["equity"] and not result["funds"]:
        raise ValueError("no holdings found: is this a Zerodha Console holdings export?")
    result["date"] = result["date"] or dt.date.today()
    return result


def resolve_fund_code(isin: str, name: str) -> str | None:
    """AMFI scheme code for a fund ISIN, by searching api.mfapi.in by name."""
    query = name.upper().replace("- DIRECT PLAN", "").replace("DIRECT PLAN", "").strip(" -")
    try:
        r = requests.get("https://api.mfapi.in/mf/search", params={"q": query}, timeout=15)
        r.raise_for_status()
        candidates = r.json()
    except (requests.RequestException, ValueError):
        return None
    direct = "DIRECT" in name.upper()
    candidates.sort(key=lambda c: ("direct" not in c["schemeName"].lower()) == direct)
    for c in candidates[:25]:
        try:
            meta = requests.get(f"https://api.mfapi.in/mf/{c['schemeCode']}/latest",
                                timeout=15).json().get("meta", {})
        except (requests.RequestException, ValueError):
            continue
        if isin in (meta.get("isin_growth"), meta.get("isin_div_reinvestment")):
            return str(c["schemeCode"])
    return None


def _sync_position(pf: Portfolio, sym: str, qty: float, avg: float, close: float,
                   long_term: float, as_on: dt.date, label: str) -> str | None:
    have = pf.open_qty(sym)
    diff = qty - have
    if abs(diff) < 1e-6:
        return None
    note = f"{HOLDINGS_NOTE}: {label}" if label else HOLDINGS_NOTE
    if diff < 0:
        pf.add("SELL", sym, -diff, close or avg, date=as_on, note=note, save=False)
        return f"{sym}: sold {-diff:g} (now {qty:g})"
    if have == 0:
        # Long-term shares were held over a year: date them so; the rest as of the statement.
        lt = min(long_term, qty)
        if lt > 0:
            pf.add("BUY", sym, lt, avg, date=as_on - dt.timedelta(days=366), note=note, save=False)
        if qty - lt > 0:
            pf.add("BUY", sym, qty - lt, avg, date=as_on, note=note, save=False)
        return f"{sym}: added {qty:g} @ {avg:,.2f}"
    lots, _ = pf.replay()
    cost_held = sum(lot.qty * lot.cost for lot in lots.get(sym, []))
    new_cost = (qty * avg - cost_held) / diff  # price of just the new shares
    pf.add("BUY", sym, diff, new_cost if new_cost > 0 else avg, date=as_on, note=note, save=False)
    return f"{sym}: bought {diff:g} more (now {qty:g})"


def import_holdings(pf: Portfolio, path: str | Path, fund_codes: dict[str, str] | None = None,
                    resolver=resolve_fund_code) -> dict:
    """Bring the portfolio in line with a Console holdings statement. Re-importing a
    newer statement adds only what changed. Buy dates are unknown, so shares in the
    'long term' column are dated a year back and the rest on the statement date."""
    h = read_holdings(path)
    fund_codes = fund_codes or {}
    changes, errors = [], []
    in_file = set()
    for e in h["equity"]:
        sym = _symbol(e["name"])
        in_file.add(sym)
        if msg := _sync_position(pf, sym, e["qty"], e["avg"], e["close"], e["long_term"],
                                 h["date"], ""):
            changes.append(msg)
    for f in h["funds"]:
        code = fund_codes.get(f["isin"]) or resolver(f["isin"], f["name"])
        if not code:
            errors.append(f"{f['name']} ({f['isin']}): couldn't find its scheme code. Find it with "
                          f"`mf search`, then re-run with --mf-code {f['isin']}=<code>")
            continue
        sym = f"MF{code}"
        in_file.add(sym)
        if msg := _sync_position(pf, sym, f["qty"], f["avg"], f["close"], 0, h["date"],
                                 f["name"].title()[:60]):
            changes.append(msg)
    gone = [s for s in pf.symbols() if s not in in_file]
    pf.save()
    return {"date": h["date"], "changes": changes, "errors": errors, "not_in_file": gone}
