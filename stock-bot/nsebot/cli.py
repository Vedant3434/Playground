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
from .portfolio import Portfolio, is_mf
from .report import evaluate_picks, format_holdings, format_picks, inr, log_picks
from .screener import market_regime, run_scan
from .universe import BENCHMARK, load_universe

REPORTS = Path("reports")
PICKS_LOG = REPORTS / "picks_log.csv"
PAPER_EQUITY = REPORTS / "paper_equity.csv"


def _date(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s) if s else None


def _portfolio(args) -> Portfolio:
    return Portfolio(args.portfolio or os.getenv("NSEBOT_PORTFOLIO", "portfolio.csv"))


def _paper(cfg) -> Portfolio:
    return Portfolio(cfg["paper"]["file"])


# ---------------- scanning ----------------

def run_daily_scan(cfg) -> dict:
    """Everything the daily screen needs: picks enriched with events and news."""
    from .market import VIX, fii_dii, flows_line, vix_line

    sectors = load_universe(cfg["scan"]["universe"])
    extra = [BENCHMARK] + ([VIX] if cfg["market"]["vix"] else [])
    hist = data.fetch_history(list(sectors) + extra, period="2y")
    bench = hist.pop(BENCHMARK, None)
    vix = hist.pop(VIX, None)
    bclose = bench["Close"] if bench is not None else None
    picks, table = run_scan(hist, sectors, bclose, cfg, fundamentals_fn=data.fetch_fundamentals)

    syms = [p.symbol for p in picks]
    if picks and cfg["events"]["enabled"]:
        from .events import corporate_events, event_warnings, fo_ban_list
        ev, banned = corporate_events(syms), fo_ban_list()
        for p in picks:
            p.warnings += event_warnings(p.symbol, ev, banned, cfg["events"]["days"])
    if picks and cfg["news"]["enabled"]:
        from .news import news_for
        news = news_for(syms, use_claude=cfg["news"]["claude"])
        for p in picks:
            n = news[p.symbol]
            if n["summary"]:
                p.news.append(n["summary"])
            elif n["headlines"]:
                p.news.append(n["headlines"][0]["title"])
            else:
                p.news.append("no notable headlines in the last 7 days")
            p.warnings += [f"bad-news keyword: {t}" for t in n["flags"][:2]]

    flows = flows_line(fii_dii()) if cfg["market"]["fii_dii"] else None
    regime = market_regime(bclose, [vix_line(vix), flows])
    text = format_picks(picks, regime, len(hist), len(table))
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"scan_{dt.date.today()}.txt").write_text(text)
    table.round(4).to_csv(REPORTS / f"scan_{dt.date.today()}_all.csv")
    log_picks(picks, PICKS_LOG)
    return {"picks": picks, "table": table, "hist": hist, "bench": bclose, "text": text}


def _notify(text: str) -> None:
    from .notify import send_telegram
    send_telegram(text)


def cmd_scan(args, cfg):
    if args.top:
        cfg["scan"]["top_n"] = args.top
    if args.universe:
        cfg["scan"]["universe"] = args.universe
    if args.fundamentals:
        cfg["scan"]["fundamentals"] = True
    if args.no_news:
        cfg["news"]["enabled"] = False
    if args.no_events:
        cfg["events"]["enabled"] = False
    text = run_daily_scan(cfg)["text"]
    print(text)
    if args.notify:
        _notify(text)


# ---------------- portfolio ----------------

def _sectors(cfg) -> dict[str, str]:
    """Sector names for holdings: the Nifty 500 list covers most stocks people own."""
    sectors = load_universe("builtin")
    for name in ("nifty500", cfg["scan"]["universe"]):
        sectors.update(load_universe(name))
    return sectors


def _histories(symbols: list[str]) -> dict[str, pd.DataFrame]:
    from .funds import latest_navs
    stocks = [s for s in symbols if not is_mf(s)]
    hist = data.fetch_history(stocks, period="1y") if stocks else {}
    funds = [s for s in symbols if is_mf(s)]
    if funds:
        hist.update(latest_navs(funds))
    return hist


def _fund_names(pf: Portfolio) -> dict[str, str]:
    names = {}
    for t in pf.trades:
        note = t["note"].removeprefix("zerodha-holdings: ")
        if is_mf(t["symbol"]) and note and not note.startswith(("SIP", "zerodha-holdings")):
            names.setdefault(t["symbol"], note)
    return names


def portfolio_view(pf: Portfolio, cfg) -> tuple[pd.DataFrame, dict, list[str]]:
    syms = pf.symbols()
    hist = _histories(syms) if syms else {}
    sectors = _sectors(cfg)
    sectors.update({s: "Mutual Fund" for s in syms if is_mf(s)})
    prices = {s: float(h["Close"].iloc[-1]) for s, h in hist.items() if len(h)}
    holdings = pf.holdings(prices, sectors)
    alerts = pf.alerts(hist, sectors, cfg) if hist else []
    return holdings, hist, alerts


def _portfolio_text(pf, cfg) -> str:
    holdings, _, alerts = portfolio_view(pf, cfg)
    names = _fund_names(pf)
    text = format_holdings(holdings)
    if not holdings.empty:
        x = pf.xirr(float(holdings["value"].sum()))
        if x is not None:
            text += f"\nXIRR (all trades, incl. sold): {x:+.1%} a year"
        elif not pf.dates_known():
            text += ("\nXIRR: not available, as some buy dates are unknown (imported from a "
                     "holdings statement). Import your tradebook for exact dates.")
        if names:
            text += "\nFunds: " + "; ".join(f"{k} = {v}" for k, v in names.items())
    if alerts:
        text += "\n\nALERTS\n" + "\n".join(f"- {a}" for a in alerts)
    return text


def cmd_trade(args, cfg):
    pf = _portfolio(args)
    pf.add(args.command, args.symbol, args.qty, args.price, date=_date(args.date),
           fees=args.fees, stop=getattr(args, "stop", None),
           target=getattr(args, "target", None), note=args.note)
    print(f"Recorded {args.command.upper()} {args.qty:g} {args.symbol.upper()} @ {args.price} "
          f"in {pf.path}")


def cmd_levels(args, cfg):
    _portfolio(args).set_levels(args.symbol, args.stop, args.target)
    print(f"Updated {args.symbol.upper()}: stop={args.stop} target={args.target}")


def cmd_portfolio(args, cfg):
    print(_portfolio_text(_portfolio(args), cfg))


def cmd_tax(args, cfg):
    today = dt.date.today()
    fy = args.fy or (today.year if today.month >= 4 else today.year - 1)
    rep = _portfolio(args).tax_report(fy)
    print(f"Realised capital gains, {rep['fy']}")
    for r in rep["sales"]:
        print(f"  {r['sell_date']} {r['symbol']:<12} {r['qty']:>9.3f}  held {r['days']:>4}d  "
              f"{r['term']:<8} gain {inr(r['gain'])}")
    print(f"Net STCG {inr(rep['stcg'])} | Net LTCG {inr(rep['ltcg'])} (first ₹1.25 lakh exempt)")
    if rep["intraday"]:
        print(f"Intraday (same-day) result {inr(rep['intraday'])}: taxed as speculative "
              "business income at your slab rate, not included below")
    print(f"Estimated tax {inr(rep['tax_estimate'])} (STCG 20%, LTCG 12.5%, equity and "
          "equity funds; before cess/surcharge - verify with a CA)")


def cmd_track(args, cfg):
    if not PICKS_LOG.exists():
        print("No picks logged yet. Run `scan` first.")
        return
    rows = list(csv.DictReader(PICKS_LOG.open()))
    df = evaluate_picks(rows, data.fetch_history(sorted({r["symbol"] for r in rows}), period="2y"))
    if df.empty:
        print("No price data for logged picks.")
        return
    print(df.to_string(index=False, formatters={"ret": "{:+.1%}".format}))
    print(f"\n{len(df)} picks | avg return {df['ret'].mean():+.1%} | "
          f"hit target {(df.outcome == 'target').mean():.0%} | "
          f"stopped {(df.outcome == 'stopped').mean():.0%}")


# ---------------- Zerodha ----------------

def cmd_import_zerodha(args, cfg):
    from .zerodha import import_holdings, import_tradebook
    pf = _portfolio(args)
    if str(args.file).lower().endswith((".xlsx", ".xls")):
        codes = dict(x.split("=", 1) for x in args.mf_code)
        res = import_holdings(pf, args.file, fund_codes=codes)
        print(f"Holdings statement as on {res['date']} -> {pf.path}")
        print("\n".join(f"  {c}" for c in res["changes"]) or "  already up to date")
        for e in res["errors"]:
            print(f"  ! {e}")
        if res["not_in_file"]:
            print(f"  Not in this statement (sold, or tracked elsewhere): "
                  f"{', '.join(res['not_in_file'])}. Record sales with `sell` if needed.")
        print("Buy dates aren't in a holdings statement: shares Zerodha marks long-term are "
              "dated a year back, the rest on the statement date. Import the tradebook "
              "for exact tax dates and XIRR.")
        return
    res = import_tradebook(pf, args.file)
    print(f"Imported {res['added']} orders into {pf.path} "
          f"({res['skipped']} already there, {len(res['errors'])} problems)")
    for e in res["errors"][:20]:
        print(f"  ! {e}")
    if res["errors"]:
        print("  Sells without a matching buy usually mean the shares were bought before "
              "the tradebook's date range. Download a longer range and import again.")


def cmd_kite(args, cfg):
    from .zerodha import Kite, reconcile
    kite = Kite()
    if args.kite_cmd == "login":
        print("1. Open this link and log in to Kite:\n   " + kite.login_url())
        print("2. You'll be sent to your app's redirect URL. Copy the request_token from it.")
        print("3. Run: python -m nsebot kite session <request_token>")
    elif args.kite_cmd == "session":
        kite.create_session(args.request_token)
        print("Kite session saved for today (.kite_token). Now run: python -m nsebot kite sync")
    elif args.kite_cmd == "sync":
        pf = _portfolio(args)
        lines = reconcile(pf, kite.holdings(), apply=args.apply)
        if not lines:
            print("Local portfolio matches Kite holdings.")
            return
        print("\n".join(lines))
        if args.apply:
            print(f"Adjustments written to {pf.path}. They are dated today, so for correct "
                  "tax holding periods import the tradebook instead where you can.")
        else:
            print("Run with --apply to add these adjustments.")


# ---------------- research ----------------

def cmd_news(args, cfg):
    from .news import news_for
    for sym, n in news_for([s.upper() for s in args.symbols], cfg["news"]["claude"]).items():
        print(f"\n{sym}")
        if n["summary"]:
            print(f"  Claude: {n['summary']}")
        for h in n["headlines"]:
            flag = "!" if h["title"] in n["flags"] else " "
            print(f" {flag} {h['date'] or ''} {h['title']}")
        if not n["headlines"]:
            print("   no headlines in the last 7 days")


def cmd_events(args, cfg):
    from .events import corporate_events, event_warnings, fo_ban_list
    syms = [s.upper() for s in args.symbols]
    ev, banned = corporate_events(syms), fo_ban_list()
    print(f"F&O ban list today: {', '.join(sorted(banned)) or 'none'}")
    for s in syms:
        e = ev.get(s, {})
        print(f"{s}: results {e.get('results', '-')}, ex-dividend {e.get('ex_dividend', '-')}")
        for w in event_warnings(s, ev, banned, days=args.days):
            print(f"   ! {w}")


def cmd_market(args, cfg):
    from .market import VIX, fii_dii, flows_line, vix_line
    hist = data.fetch_history([BENCHMARK, VIX], period="2y")
    b = hist.get(BENCHMARK)
    print(market_regime(b["Close"] if b is not None else None,
                        [vix_line(hist.get(VIX)), flows_line(fii_dii())]))


# ---------------- mutual funds ----------------

def cmd_mf(args, cfg):
    from . import funds
    if args.mf_cmd == "search":
        for r in funds.search(args.query)[:20]:
            print(f"{r['schemeCode']:>8}  {r['schemeName']}")
        print("\nPick the 'Direct Plan - Growth' code if that's what you hold.")
        return
    pf = _portfolio(args)
    if args.mf_cmd == "buy":
        d, nav, units = funds.buy(pf, args.code, args.amount, _date(args.date))
        pf.save()
        print(f"Bought {units:g} units of MF{args.code} at NAV {nav} on {d}")
    elif args.mf_cmd == "sell":
        name, navs = funds.nav_history(args.code)
        hit = funds.nav_on_or_after(navs, _date(args.date) or dt.date.today())
        d, nav = hit or (navs.index[-1].date(), float(navs.iloc[-1]))
        pf.add("SELL", f"MF{args.code}", args.units, nav, date=d, note=name[:60])
        print(f"Sold {args.units:g} units of MF{args.code} at NAV {nav} on {d}")
    elif args.mf_cmd == "sip":
        added = funds.record_sip(pf, args.code, args.amount, args.day, _date(args.start),
                                 _date(args.end))
        print(f"Recorded {len(added)} SIP instalments for MF{args.code}")
        for d, nav, units in added[-6:]:
            print(f"  {d}  NAV {nav:<10} {units:g} units")


# ---------------- paper trading ----------------

def _paper_step(cfg, scan) -> str:
    from .paper import record_equity, run
    pf, capital = _paper(cfg), cfg["paper"]["capital"]
    hist = dict(scan["hist"])
    missing = [s for s in pf.symbols() if s not in hist]
    if missing:
        hist.update(data.fetch_history(missing, period="1y"))
    log = run(pf, scan["picks"], hist, capital)
    bench = scan["bench"]
    row = record_equity(pf, hist, capital, None if bench is None else float(bench.iloc[-1]),
                        PAPER_EQUITY)
    return ("PAPER TRADING\n" + ("\n".join(f"- {x}" for x in log) or "- no changes") +
            f"\nPaper account ₹{row['equity']:,.0f} (cash ₹{row['cash']:,.0f}, "
            f"{row['equity'] / capital - 1:+.1%} since start)")


def cmd_paper(args, cfg):
    if args.paper_cmd == "run":
        cfg["news"]["enabled"] = cfg["events"]["enabled"] = False
        print(_paper_step(cfg, run_daily_scan(cfg)))
    elif args.paper_cmd == "show":
        print(_portfolio_text(_paper(cfg), cfg))
        if PAPER_EQUITY.exists():
            e = pd.read_csv(PAPER_EQUITY)
            print(f"\nPaper account history: {len(e)} days, now ₹{e['equity'].iloc[-1]:,.0f} "
                  f"({e['equity'].iloc[-1] / cfg['paper']['capital'] - 1:+.1%})")


# ---------------- dashboard / backtest / daily ----------------

def cmd_dashboard(args, cfg):
    from .dashboard import build
    pf = _portfolio(args)
    holdings, _, _ = portfolio_view(pf, cfg)
    x = pf.xirr(float(holdings["value"].sum())) if not holdings.empty else None
    equity = pd.read_csv(PAPER_EQUITY) if PAPER_EQUITY.exists() else pd.DataFrame()
    picks = pd.DataFrame()
    if PICKS_LOG.exists():
        rows = list(csv.DictReader(PICKS_LOG.open()))
        picks = evaluate_picks(rows, data.fetch_history(sorted({r["symbol"] for r in rows}),
                                                        period="2y"))
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / "dashboard.html"
    out.write_text(build(holdings, x, equity, picks, cfg["paper"]["capital"]), encoding="utf-8")
    print(f"Dashboard written to {out.resolve()}")


def cmd_backtest(args, cfg):
    from .backtest import backtest, load_members
    members = load_members(args.members) if args.members else None
    sectors = load_universe(cfg["scan"]["universe"])
    syms = set(sectors) | ({s for s, _, _ in members} if members else set())
    hist = data.fetch_history(sorted(syms) + [BENCHMARK], period=f"{args.years + 1}y")
    bench = hist.pop(BENCHMARK)
    res = backtest(hist, sectors, bench, cfg, hold_days=args.hold,
                   exits=not args.no_exits, members=members)
    if res["periods"].empty:
        print("Not enough history to backtest.")
        return
    print(res["periods"].to_string(index=False, formatters={
        "strategy": "{:+.1%}".format, "nifty": "{:+.1%}".format}))
    for k in ("strategy", "nifty"):
        s = res[k]
        print(f"{k:>9}: total {s['total']:+.1%}  CAGR {s['cagr']:+.1%}  "
              f"max drawdown {s['max_dd']:.1%}  winning periods {s['win_rate']:.0%}")
    if ts := res["trade_stats"]:
        print(f"   trades: {ts['trades']}, {ts['win_rate']:.0%} winners, avg win "
              f"{ts['avg_win']:+.1%}, avg loss {ts['avg_loss']:+.1%}, exits {ts['exits']}")
    print(f"Beat Nifty in {res['beat_nifty']:.0%} of periods.")
    if members:
        if res["missing_members"]:
            print(f"No price data for {len(res['missing_members'])} past members (likely "
                  f"delisted): {', '.join(res['missing_members'][:15])}")
    else:
        print("Uses current index members (survivorship bias: optimistic). "
              "Pass --members for historical membership.")


def cmd_daily(args, cfg):
    """Scan + paper trading + portfolio review in one message; for a scheduler."""
    scan = run_daily_scan(cfg)
    text = scan["text"]
    if cfg["paper"]["enabled"]:
        text += "\n\n" + _paper_step(cfg, scan)
    pf = _portfolio(args)
    if pf.trades:
        text += "\n\nYOUR PORTFOLIO\n" + _portfolio_text(pf, cfg)
    print(text)
    if args.notify:
        _notify(text)


# ---------------- parser ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nsebot", description="NSE screener and portfolio manager")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--portfolio", help="trade log CSV (default $NSEBOT_PORTFOLIO or portfolio.csv)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="find today's top stock ideas")
    s.add_argument("--top", type=int)
    s.add_argument("--universe", help="nifty50|nifty100|nifty200|nifty500|midcap150|builtin|file:x.csv")
    s.add_argument("--fundamentals", action="store_true", help="also filter on PE/ROE/debt")
    s.add_argument("--no-news", action="store_true")
    s.add_argument("--no-events", action="store_true")
    s.add_argument("--notify", action="store_true", help="send to Telegram")
    s.set_defaults(fn=cmd_scan)

    for side in ("buy", "sell"):
        t = sub.add_parser(side, help=f"record a stock {side}")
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

    sub.add_parser("portfolio", help="holdings, P&L, XIRR, alerts").set_defaults(fn=cmd_portfolio)

    tx = sub.add_parser("tax", help="realised STCG/LTCG for a financial year")
    tx.add_argument("--fy", type=int, help="FY start year, e.g. 2026 for FY2026-27")
    tx.set_defaults(fn=cmd_tax)

    sub.add_parser("track", help="how past picks have done").set_defaults(fn=cmd_track)

    iz = sub.add_parser("import-zerodha",
                        help="import a Zerodha tradebook (.csv) or holdings statement (.xlsx)")
    iz.add_argument("file")
    iz.add_argument("--mf-code", action="append", default=[], metavar="ISIN=CODE",
                    help="scheme code for a fund, if it can't be found automatically")
    iz.set_defaults(fn=cmd_import_zerodha)

    k = sub.add_parser("kite", help="Kite Connect: login, then sync holdings")
    ksub = k.add_subparsers(dest="kite_cmd", required=True)
    ksub.add_parser("login")
    ks = ksub.add_parser("session")
    ks.add_argument("request_token")
    ky = ksub.add_parser("sync")
    ky.add_argument("--apply", action="store_true", help="write adjustment trades")
    k.set_defaults(fn=cmd_kite)

    n = sub.add_parser("news", help="recent headlines and red flags")
    n.add_argument("symbols", nargs="+")
    n.set_defaults(fn=cmd_news)

    e = sub.add_parser("events", help="results/ex-dividend dates and F&O ban")
    e.add_argument("symbols", nargs="+")
    e.add_argument("--days", type=int, default=10)
    e.set_defaults(fn=cmd_events)

    sub.add_parser("market", help="Nifty trend, India VIX, FII/DII flows").set_defaults(fn=cmd_market)

    m = sub.add_parser("mf", help="mutual funds and SIPs")
    msub = m.add_subparsers(dest="mf_cmd", required=True)
    ms = msub.add_parser("search")
    ms.add_argument("query")
    mb = msub.add_parser("buy", help="lump-sum purchase in ₹")
    mb.add_argument("code")
    mb.add_argument("amount", type=float)
    mb.add_argument("--date")
    mx = msub.add_parser("sell", help="redeem units")
    mx.add_argument("code")
    mx.add_argument("units", type=float)
    mx.add_argument("--date")
    mp = msub.add_parser("sip", help="record monthly SIP instalments")
    mp.add_argument("code")
    mp.add_argument("amount", type=float)
    mp.add_argument("--day", type=int, required=True, help="day of month the SIP runs")
    mp.add_argument("--from", dest="start", required=True, help="first instalment YYYY-MM-DD")
    mp.add_argument("--to", dest="end", help="last date to record (default today)")
    m.set_defaults(fn=cmd_mf)

    pp = sub.add_parser("paper", help="paper-trade the daily picks")
    psub = pp.add_subparsers(dest="paper_cmd", required=True)
    psub.add_parser("run")
    psub.add_parser("show")
    pp.set_defaults(fn=cmd_paper)

    sub.add_parser("dashboard", help="write reports/dashboard.html").set_defaults(fn=cmd_dashboard)

    b = sub.add_parser("backtest", help="test the screener on past data")
    b.add_argument("--years", type=int, default=3)
    b.add_argument("--hold", type=int, default=20, help="holding period, trading days")
    b.add_argument("--no-exits", action="store_true", help="ignore stops/targets")
    b.add_argument("--members", help="CSV of past index members: symbol,from,to")
    b.set_defaults(fn=cmd_backtest)

    d = sub.add_parser("daily", help="scan + paper trade + portfolio review")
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
