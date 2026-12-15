"""Command line: python -m nsebot <command> ..."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys
from pathlib import Path

import pandas as pd

from . import data
from .config import load_config
from .portfolio import Portfolio
from .report import format_holdings, format_picks, inr, log_picks
from .screener import market_regime, run_scan
from .universe import BENCHMARK, load_universe

REPORTS = Path("reports")


def _portfolio(args) -> Portfolio:
    return Portfolio(args.portfolio or os.getenv("NSEBOT_PORTFOLIO", "portfolio.csv"))


def _scan_text(cfg, notify=False) -> str:
    sectors = load_universe(cfg["scan"]["universe"])
    hist = data.fetch_history(list(sectors) + [BENCHMARK], period="2y")
    bench = hist.pop(BENCHMARK, None)
    bclose = bench["Close"] if bench is not None else None
    picks, table = run_scan(hist, sectors, bclose, cfg,
                            fundamentals_fn=data.fetch_fundamentals)
    text = format_picks(picks, market_regime(bclose), len(hist), len(table))
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"scan_{dt.date.today()}.txt").write_text(text)
    table.round(4).to_csv(REPORTS / f"scan_{dt.date.today()}_all.csv")
    log_picks(picks, REPORTS / "picks_log.csv")
    return text


def cmd_scan(args, cfg):
    if args.top:
        cfg["scan"]["top_n"] = args.top
    if args.universe:
        cfg["scan"]["universe"] = args.universe
    if args.fundamentals:
        cfg["scan"]["fundamentals"] = True
    text = _scan_text(cfg)
    print(text)
    if args.notify:
        from .notify import send_telegram
        send_telegram(text)


def _holdings_with_history(pf: Portfolio, cfg):
    syms = pf.symbols()
    if not syms:
        return {}, {}
    sectors = load_universe("builtin")
    sectors.update(load_universe(cfg["scan"]["universe"]))
    return data.fetch_history(syms, period="1y"), sectors


def cmd_trade(args, cfg):
    pf = _portfolio(args)
    date = dt.date.fromisoformat(args.date) if args.date else None
    pf.add(args.command, args.symbol, args.qty, args.price, date=date, fees=args.fees,
           stop=getattr(args, "stop", None), target=getattr(args, "target", None),
           note=args.note)
    print(f"Recorded {args.command.upper()} {args.qty:g} {args.symbol.upper()} @ {args.price} "
          f"in {pf.path}")


def cmd_levels(args, cfg):
    pf = _portfolio(args)
    pf.set_levels(args.symbol, args.stop, args.target)
    print(f"Updated {args.symbol.upper()}: stop={args.stop} target={args.target}")


def _portfolio_text(pf, cfg) -> str:
    hist, sectors = _holdings_with_history(pf, cfg)
    prices = {s: float(h["Close"].iloc[-1]) for s, h in hist.items()}
    text = format_holdings(pf.holdings(prices, sectors))
    alerts = pf.alerts(hist, sectors, cfg) if hist else []
    if alerts:
        text += "\n\nALERTS\n" + "\n".join(f"- {a}" for a in alerts)
    return text


def cmd_portfolio(args, cfg):
    print(_portfolio_text(_portfolio(args), cfg))


def cmd_tax(args, cfg):
    today = dt.date.today()
    fy = args.fy or (today.year if today.month >= 4 else today.year - 1)
    rep = _portfolio(args).tax_report(fy)
    print(f"Realised capital gains, {rep['fy']}")
    for r in rep["sales"]:
        print(f"  {r['sell_date']} {r['symbol']:<12} {r['qty']:>6.0f} sh  "
              f"held {r['days']:>4}d  {r['term']}  gain {inr(r['gain'])}")
    print(f"Net STCG {inr(rep['stcg'])} | Net LTCG {inr(rep['ltcg'])} "
          f"(first ₹1.25 lakh exempt)")
    print(f"Estimated tax {inr(rep['tax_estimate'])} (STCG 20%, LTCG 12.5%; "
          "before cess/surcharge - verify with a CA)")


def cmd_track(args, cfg):
    path = REPORTS / "picks_log.csv"
    if not path.exists():
        print("No picks logged yet. Run `scan` first.")
        return
    rows = list(csv.DictReader(path.open()))
    hist = data.fetch_history(sorted({r["symbol"] for r in rows}), period="2y")
    out = []
    for r in rows:
        h = hist.get(r["symbol"])
        if h is None:
            continue
        entry, stop, target = float(r["price"]), float(r["stop"]), float(r["target"])
        after = h[h.index > pd.Timestamp(r["date"])]
        outcome = "open"
        for low, high in zip(after["Low"], after["High"]):
            if low <= stop:
                outcome = "stopped"
                break
            if high >= target:
                outcome = "target"
                break
        out.append({"date": r["date"], "symbol": r["symbol"], "entry": entry,
                    "now": h["Close"].iloc[-1], "ret": h["Close"].iloc[-1] / entry - 1,
                    "outcome": outcome})
    df = pd.DataFrame(out)
    if df.empty:
        print("No price data for logged picks.")
        return
    print(df.to_string(index=False, formatters={"ret": "{:+.1%}".format}))
    print(f"\n{len(df)} picks | avg return {df['ret'].mean():+.1%} | "
          f"hit target {(df.outcome == 'target').mean():.0%} | "
          f"stopped {(df.outcome == 'stopped').mean():.0%}")


def cmd_backtest(args, cfg):
    from .backtest import backtest
    sectors = load_universe(cfg["scan"]["universe"])
    hist = data.fetch_history(list(sectors) + [BENCHMARK], period=f"{args.years + 1}y")
    bench = hist.pop(BENCHMARK)
    res = backtest(hist, sectors, bench, cfg, hold_days=args.hold)
    if res["periods"].empty:
        print("Not enough history to backtest.")
        return
    print(res["periods"].to_string(index=False, formatters={
        "strategy": "{:+.1%}".format, "nifty": "{:+.1%}".format}))
    for k in ("strategy", "nifty"):
        s = res[k]
        print(f"{k:>9}: total {s['total']:+.1%}  CAGR {s['cagr']:+.1%}  "
              f"max drawdown {s['max_dd']:.1%}  winning periods {s['win_rate']:.0%}")
    print(f"Beat Nifty in {res['beat_nifty']:.0%} of periods. "
          "(Uses current index members: survivorship bias makes this optimistic.)")


def cmd_daily(args, cfg):
    """Scan + portfolio review in one message; meant for a scheduler."""
    text = _scan_text(cfg)
    pf = _portfolio(args)
    if pf.trades:
        text += "\n\nYOUR PORTFOLIO\n" + _portfolio_text(pf, cfg)
    print(text)
    if args.notify:
        from .notify import send_telegram
        send_telegram(text)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nsebot", description="NSE screener and portfolio manager")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--portfolio", help="trade log CSV (default $NSEBOT_PORTFOLIO or portfolio.csv)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="find today's top stock ideas")
    s.add_argument("--top", type=int)
    s.add_argument("--universe", help="nifty50|nifty100|nifty200|nifty500|midcap150|builtin|file:x.csv")
    s.add_argument("--fundamentals", action="store_true", help="also filter on PE/ROE/debt")
    s.add_argument("--notify", action="store_true", help="send to Telegram")
    s.set_defaults(fn=cmd_scan)

    for side in ("buy", "sell"):
        t = sub.add_parser(side, help=f"record a {side}")
        t.add_argument("symbol")
        t.add_argument("qty", type=float)
        t.add_argument("price", type=float)
        t.add_argument("--date", help="YYYY-MM-DD (default today)")
        t.add_argument("--fees", type=float, default=0.0, help="brokerage+taxes in ₹")
        t.add_argument("--note", default="")
        if side == "buy":
            t.add_argument("--stop", type=float)
            t.add_argument("--target", type=float)
        t.set_defaults(fn=cmd_trade)

    lv = sub.add_parser("levels", help="set stop-loss/target on a holding")
    lv.add_argument("symbol")
    lv.add_argument("--stop", type=float)
    lv.add_argument("--target", type=float)
    lv.set_defaults(fn=cmd_levels)

    sub.add_parser("portfolio", help="holdings, P&L, allocation, alerts").set_defaults(fn=cmd_portfolio)

    tx = sub.add_parser("tax", help="realised STCG/LTCG for a financial year")
    tx.add_argument("--fy", type=int, help="FY start year, e.g. 2026 for FY2026-27")
    tx.set_defaults(fn=cmd_tax)

    sub.add_parser("track", help="how past picks have done").set_defaults(fn=cmd_track)

    b = sub.add_parser("backtest", help="test the screener on past data")
    b.add_argument("--years", type=int, default=3)
    b.add_argument("--hold", type=int, default=20, help="holding period, trading days")
    b.set_defaults(fn=cmd_backtest)

    d = sub.add_parser("daily", help="scan + portfolio review (for schedulers)")
    d.add_argument("--notify", action="store_true")
    d.set_defaults(fn=cmd_daily)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    try:
        args.fn(args, cfg)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
