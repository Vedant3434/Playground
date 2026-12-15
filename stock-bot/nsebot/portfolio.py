"""Portfolio manager: a plain CSV trade log, FIFO lots, P&L, alerts and
Indian capital-gains estimates."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from . import indicators as ind

COLUMNS = ["date", "symbol", "side", "qty", "price", "fees", "stop", "target", "note"]

# Listed equity, post-23 Jul 2024 rules. Change here if the Budget changes them.
STCG_RATE = 0.20
LTCG_RATE = 0.125
LTCG_EXEMPTION = 125000
LTCG_MIN_DAYS = 365  # held more than 12 months
MF_PREFIX = "MF"     # mutual funds are stored as MF<scheme code>, e.g. MF122639


def is_mf(symbol: str) -> bool:
    return symbol.startswith(MF_PREFIX) and symbol[len(MF_PREFIX):].isdigit()


def xirr(flows: list[tuple[dt.date, float]]) -> float | None:
    """Annualised return of dated cash flows (money out negative, money in positive)."""
    if len(flows) < 2 or not (any(a < 0 for _, a in flows) and any(a > 0 for _, a in flows)):
        return None
    t0 = min(d for d, _ in flows)

    def npv(r):
        return sum(a / (1 + r) ** ((d - t0).days / 365.0) for d, a in flows)

    lo, hi = -0.9999, 100.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):  # bisection: slow but never diverges
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


@dataclass
class Lot:
    date: dt.date
    qty: float
    cost: float  # per share, including buy fees


def _f(x) -> float | None:
    return float(x) if x not in (None, "") and pd.notna(x) else None


class Portfolio:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.trades: list[dict] = []
        if self.path.exists():
            with self.path.open(newline="") as f:
                self.trades = list(csv.DictReader(f))

    # ---------- recording trades ----------
    def save(self) -> None:
        with self.path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(self.trades)

    def add(self, side: str, symbol: str, qty: float, price: float,
            date: dt.date | None = None, fees: float = 0.0,
            stop: float | None = None, target: float | None = None,
            note: str = "", save: bool = True) -> None:
        side, symbol = side.upper(), symbol.upper()
        if side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        if qty <= 0 or price <= 0:
            raise ValueError("qty and price must be positive")
        date = date or dt.date.today()
        if side == "SELL":
            held = self.open_qty(symbol, as_of=date)
            if qty > held + 1e-9:
                raise ValueError(f"cannot sell {qty} {symbol}: only {held} held on {date}")
        self.trades.append({"date": date.isoformat(), "symbol": symbol, "side": side,
                            "qty": qty, "price": price, "fees": fees,
                            "stop": "" if stop is None else stop,
                            "target": "" if target is None else target, "note": note})
        if save:
            self.save()

    def set_levels(self, symbol: str, stop: float | None, target: float | None) -> None:
        """Update stop/target on the latest buy of `symbol`."""
        for t in reversed(self.trades):
            if t["symbol"] == symbol.upper() and t["side"] == "BUY":
                if stop is not None:
                    t["stop"] = stop
                if target is not None:
                    t["target"] = target
                self.save()
                return
        raise ValueError(f"no buy of {symbol} recorded")

    # ---------- FIFO accounting ----------
    def _sorted(self, as_of: dt.date | None = None):
        rows = sorted(enumerate(self.trades), key=lambda it: (it[1]["date"], it[0]))
        for _, t in rows:
            d = dt.date.fromisoformat(t["date"])
            if as_of is None or d <= as_of:
                yield d, t

    def replay(self, as_of: dt.date | None = None):
        """Returns (open lots per symbol, realised sales list)."""
        lots: dict[str, list[Lot]] = {}
        realised: list[dict] = []
        for d, t in self._sorted(as_of):
            sym, qty, price = t["symbol"], float(t["qty"]), float(t["price"])
            fees = _f(t["fees"]) or 0.0
            if t["side"] == "BUY":
                lots.setdefault(sym, []).append(Lot(d, qty, price + fees / qty))
                continue
            remaining, net_px = qty, price - fees / qty
            queue = lots.get(sym, [])
            while remaining > 1e-9 and queue:
                lot = queue[0]
                take = min(lot.qty, remaining)
                held_days = (d - lot.date).days
                realised.append({
                    "symbol": sym, "buy_date": lot.date, "sell_date": d, "qty": take,
                    "cost": take * lot.cost, "proceeds": take * net_px,
                    "gain": take * (net_px - lot.cost), "days": held_days,
                    "term": ("INTRADAY" if held_days == 0 else
                             "LTCG" if held_days > LTCG_MIN_DAYS else "STCG")})
                lot.qty -= take
                remaining -= take
                if lot.qty <= 1e-9:
                    queue.pop(0)
        return {s: q for s, q in lots.items() if q}, realised

    def open_qty(self, symbol: str, as_of: dt.date | None = None) -> float:
        lots, _ = self.replay(as_of)
        return sum(lot.qty for lot in lots.get(symbol.upper(), []))

    def symbols(self) -> list[str]:
        return sorted(self.replay()[0])

    def levels(self, symbol: str) -> tuple[float | None, float | None]:
        stop = target = None
        for t in self.trades:
            if t["symbol"] == symbol and t["side"] == "BUY":
                stop = _f(t["stop"]) if _f(t["stop"]) is not None else stop
                target = _f(t["target"]) if _f(t["target"]) is not None else target
        return stop, target

    # ---------- views ----------
    def holdings(self, prices: dict[str, float], sectors: dict[str, str]) -> pd.DataFrame:
        lots, _ = self.replay()
        rows = []
        for sym, q in lots.items():
            qty = sum(lot.qty for lot in q)
            invested = sum(lot.qty * lot.cost for lot in q)
            ltp = prices.get(sym)
            value = qty * ltp if ltp else float("nan")
            stop, target = self.levels(sym)
            rows.append({"symbol": sym, "sector": sectors.get(sym, "Unknown"),
                         "qty": qty, "avg_cost": invested / qty, "ltp": ltp,
                         "invested": invested, "value": value,
                         "pnl": value - invested, "pnl_pct": value / invested - 1,
                         "first_buy": min(lot.date for lot in q),
                         "stop": stop, "target": target})
        df = pd.DataFrame(rows)
        if not df.empty:
            df["weight"] = df["value"] / df["value"].sum()
            df = df.sort_values("value", ascending=False).reset_index(drop=True)
        return df

    def alerts(self, histories: dict[str, pd.DataFrame], sectors: dict[str, str],
               cfg: dict) -> list[str]:
        risk = cfg["risk"]
        prices = {s: float(h["Close"].iloc[-1]) for s, h in histories.items() if len(h)}
        h = self.holdings(prices, sectors)
        out: list[str] = []
        if h.empty:
            return out
        # Concentration limits mean little with only a few stocks, so wait for enough of them.
        n_stocks = int((~h["symbol"].map(is_mf)).sum())
        check_weights = n_stocks >= risk.get("min_holdings_for_weight_alerts", 5)
        for r in h.itertuples():
            if r.ltp is None or pd.isna(r.ltp):
                out.append(f"{r.symbol}: no price data")
                continue
            if r.stop is not None and r.ltp <= r.stop:
                out.append(f"STOP HIT {r.symbol}: {r.ltp:.2f} <= stop {r.stop:.2f}")
            elif r.target is not None and r.ltp >= r.target:
                out.append(f"TARGET HIT {r.symbol}: {r.ltp:.2f} >= target "
                           f"{r.target:.2f} - consider booking or trailing")
            if is_mf(r.symbol):
                continue  # funds are diversified; stop/weight rules don't apply
            hist = histories.get(r.symbol)
            if hist is not None and len(hist) > 20:
                since = hist[hist.index.date >= r.first_buy]
                if len(since):
                    trail = since["Close"].max() - risk["trail_atr"] * ind.atr(hist).iloc[-1]
                    if r.ltp <= trail and (r.stop is None or trail > r.stop):
                        out.append(f"TRAILING STOP {r.symbol}: {r.ltp:.2f} fell "
                                   f"{risk['trail_atr']:.0f} ATR off its high since buying")
            if r.stop is None and r.pnl_pct <= -0.15:
                out.append(f"{r.symbol} down {r.pnl_pct:.0%} with no stop-loss set")
            if check_weights and r.weight > risk["max_position_weight"]:
                out.append(f"{r.symbol} is {r.weight:.0%} of portfolio "
                           f"(limit {risk['max_position_weight']:.0%})")
        stocks = h[~h["symbol"].map(is_mf)] if check_weights else h.iloc[0:0]
        for sec, w in stocks.groupby("sector")["weight"].sum().items():
            if w > risk["max_sector_weight"]:
                out.append(f"Sector {sec} is {w:.0%} of portfolio "
                           f"(limit {risk['max_sector_weight']:.0%})")
        return out

    def cash_flows(self) -> list[tuple[dt.date, float]]:
        out = []
        for d, t in self._sorted():
            amt = float(t["qty"]) * float(t["price"])
            fees = _f(t["fees"]) or 0.0
            out.append((d, -(amt + fees) if t["side"] == "BUY" else amt - fees))
        return out

    def dates_known(self) -> bool:
        """False if any trade came from a holdings snapshot (buy date unknown)."""
        return not any(t.get("note", "").startswith("zerodha-holdings") and t["side"] == "BUY"
                       for t in self.trades)

    def xirr(self, current_value: float, today: dt.date | None = None) -> float | None:
        if not self.dates_known():
            return None
        return xirr(self.cash_flows() + [(today or dt.date.today(), current_value)])

    def tax_report(self, fy_start_year: int) -> dict:
        """Estimated capital-gains tax for FY fy_start_year-(fy_start_year+1)."""
        start, end = dt.date(fy_start_year, 4, 1), dt.date(fy_start_year + 1, 3, 31)
        _, realised = self.replay()
        rows = [r for r in realised if start <= r["sell_date"] <= end]
        st = sum(r["gain"] for r in rows if r["term"] == "STCG")
        lt = sum(r["gain"] for r in rows if r["term"] == "LTCG")
        # Short-term losses can offset long-term gains; long-term losses only LTCG.
        if st < 0:
            lt, st = lt + st, 0.0
        taxable_lt = max(lt - LTCG_EXEMPTION, 0.0)
        intraday = sum(r["gain"] for r in rows if r["term"] == "INTRADAY")
        return {"fy": f"FY{fy_start_year}-{str(fy_start_year + 1)[-2:]}",
                "sales": rows, "stcg": st, "ltcg": lt, "intraday": intraday,
                "tax_estimate": STCG_RATE * max(st, 0) + LTCG_RATE * taxable_lt}
