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
from .report import (evaluate_picks, finish, format_core, format_header, format_holdings,
                     format_trades, inr, log_picks)
from .screener import market_regime, run_trade_scan
from .universe import BENCHMARK, load_universe

REPORTS = Path("reports")
TRADES_LOG = REPORTS / "trades_log.csv"
CORE_LOG = REPORTS / "core_log.csv"
PAPER_EQUITY = REPORTS / "paper_trades_equity.csv"


def _date(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s) if s else None


def _portfolio(args) -> Portfolio:
    return Portfolio(args.portfolio or os.getenv("NSEBOT_PORTFOLIO", "portfolio.csv"))


def _paper(cfg) -> Portfolio:
    return Portfolio(cfg["paper"]["file"])


# ---------------- scanning ----------------

def load_market(cfg) -> dict:
    """Prices for the universe, the Nifty and India VIX, plus the market summary."""
    from .market import VIX, fii_dii, flows_line, vix_line

    sectors = load_universe(cfg["universe"])
    extra = [BENCHMARK] + ([VIX] if cfg["market"]["vix"] else [])
    hist = data.fetch_history(list(sectors) + extra, period="2y")
    bench = hist.pop(BENCHMARK, None)
    vix = hist.pop(VIX, None)
    bclose = bench["Close"] if bench is not None else None
    vix_last = float(vix["Close"].dropna().iloc[-1]) if vix is not None and len(vix) else None
    flows = flows_line(fii_dii()) if cfg["market"]["fii_dii"] else None
    return {"sectors": sectors, "hist": hist, "bench": bclose, "vix": vix_last,
            "regime": market_regime(bclose, [vix_line(vix), flows])}


def _enrich(picks: list, cfg) -> None:
    """Add event warnings and news to picks (trades or core ideas)."""
    syms = [p.symbol for p in picks]
    if not syms:
        return
    if cfg["events"]["enabled"]:
        from .events import corporate_events, event_warnings, fo_ban_list
        ev, banned = corporate_events(syms), fo_ban_list()
        for p in picks:
            p.warnings += event_warnings(p.symbol, ev, banned, cfg["events"]["days"])
    if cfg["news"]["enabled"]:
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


def run_trades(m: dict, cfg) -> dict:
    picks, info = run_trade_scan(m["hist"], m["sectors"], m["bench"], cfg, vix=m["vix"])
    _enrich(picks, cfg)
    log_picks(picks, TRADES_LOG)
    return {"picks": picks, "info": info, "text": format_trades(picks, info)}


class _FundCache:
    """Fetch each stock's fundamentals at most once per run."""
    def __init__(self):
        self.data: dict[str, dict] = {}

    def __call__(self, symbols: list[str]) -> dict[str, dict]:
        need = [s for s in symbols if s not in self.data]
        if need:
            self.data.update(data.fetch_fundamentals(need))
        return {s: self.data[s] for s in symbols if s in self.data}


def core_due(cfg, today: dt.date | None = None) -> bool:
    """True on the first run of the week, on or after the configured weekday."""
    today = today or dt.date.today()
    if today.weekday() < cfg["core"]["weekday"]:
        return False
    if CORE_LOG.exists():
        week = today.isocalendar()[:2]
        for r in csv.DictReader(CORE_LOG.open()):
            if dt.date.fromisoformat(r["date"]).isocalendar()[:2] == week:
                return False
    return True


def run_core(m: dict, cfg, funds: _FundCache) -> dict:
    from .longterm import run_core_scan
    picks, info = run_core_scan(m["hist"], m["sectors"], cfg, funds)
    _enrich(picks, cfg)
    if picks:
        log_picks(picks, CORE_LOG)
    return {"picks": picks, "info": info, "text": format_core(picks, info)}


def _save_report(name: str, text: str) -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{name}_{dt.date.today()}.txt").write_text(text)


def _notify(text: str) -> None:
    from .notify import send_telegram
    send_telegram(text)


def _apply_scan_flags(args, cfg) -> None:
    if getattr(args, "universe", None):
        cfg["universe"] = args.universe
    if getattr(args, "no_news", False):
        cfg["news"]["enabled"] = False
    if getattr(args, "no_events", False):
        cfg["events"]["enabled"] = False


def cmd_trades(args, cfg):
    _apply_scan_flags(args, cfg)
    m = load_market(cfg)
    text = finish(format_header(m["regime"]) + "\n\n" + run_trades(m, cfg)["text"])
    _save_report("trades", text)
    print(text)
    if args.notify:
        _notify(text)


def cmd_core(args, cfg):
    _apply_scan_flags(args, cfg)
    m = load_market(cfg)
    text = finish(format_header(m["regime"]) + "\n\n" + run_core(m, cfg, _FundCache())["text"])
    _save_report("core", text)
    print(text)
    if args.notify:
        _notify(text)


# ---------------- portfolio ----------------

def _sectors(cfg) -> dict[str, str]:
    """Sector names for holdings: the Nifty 500 list covers most stocks people own."""
    sectors = load_universe("builtin")
    for name in ("nifty500", cfg["universe"]):
        sectors.update(load_universe(name))
    return sectors


def _histories(symbols: list[str]) -> dict[str, pd.DataFrame]:
    from .funds import latest_navs
    stocks = [s for s in symbols if not is_mf(s)]
    hist = data.fetch_history(stocks, period="2y") if stocks else {}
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


def portfolio_view(pf: Portfolio, cfg, fundamentals=None) -> tuple[pd.DataFrame, dict, list[str]]:
    syms = pf.symbols()
    hist = _histories(syms) if syms else {}
    sectors = _sectors(cfg)
    sectors.update({s: "Mutual Fund" for s in syms if is_mf(s)})
    prices = {s: float(h["Close"].iloc[-1]) for s, h in hist.items() if len(h)}
    holdings = pf.holdings(prices, sectors)
    alerts = pf.alerts(hist, sectors, cfg, fundamentals=fundamentals) if hist else []
    return holdings, hist, alerts


def _portfolio_text(pf, cfg, fundamentals=None) -> str:
    holdings, _, alerts = portfolio_view(pf, cfg, fundamentals)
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
           target=getattr(args, "target", None), note=args.note,
           kind=getattr(args, "kind", None))
    print(f"Recorded {args.command.upper()} {args.qty:g} {args.symbol.upper()} @ {args.price} "
          f"in {pf.path}")


def cmd_tag(args, cfg):
    pf = _portfolio(args)
    pf.set_kind(args.symbol, args.kind)
    print(f"{args.symbol.upper()} is now a {args.kind} holding"
          + (" (stop, target and trailing-stop alerts)" if args.kind == "trade"
             else " (long-term checks: trend, quality, tax timing)"))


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


def picks_history() -> pd.DataFrame:
    """Every logged trade and core idea, with how it has done since."""
    logs = {kind: list(csv.DictReader(path.open()))
            for kind, path in (("trade", TRADES_LOG), ("core", CORE_LOG)) if path.exists()}
    syms = sorted({r["symbol"] for rows in logs.values() for r in rows})
    if not syms:
        return pd.DataFrame()
    hist = data.fetch_history(syms, period="2y")
    parts = []
    for kind, rows in logs.items():
        df = evaluate_picks(rows, hist)
        if not df.empty:
            parts.append(df.assign(type=kind))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def cmd_track(args, cfg):
    df = picks_history()
    if df.empty:
        print("No trades or core ideas logged yet. They're recorded by `daily`, `trades` and `core`.")
        return
    for kind, label in (("trade", "Short-term trades"), ("core", "Long-term ideas")):
        part = df[df["type"] == kind]
        if part.empty:
            continue
        print(f"\n{label}")
        print(part.drop(columns="type").to_string(index=False,
                                                  formatters={"ret": "{:+.1%}".format}))
        line = f"{len(part)} picks | avg return {part['ret'].mean():+.1%}"
        if kind == "trade":
            line += (f" | hit target {(part.outcome == 'target').mean():.0%} | "
                     f"stopped {(part.outcome == 'stopped').mean():.0%}")
        print(line)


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


def market_text() -> str:
    from .market import VIX, fii_dii, flows_line, vix_line
    hist = data.fetch_history([BENCHMARK, VIX], period="2y")
    b = hist.get(BENCHMARK)
    return market_regime(b["Close"] if b is not None else None,
                         [vix_line(hist.get(VIX)), flows_line(fii_dii())])


def cmd_market(args, cfg):
    print(market_text())


def cmd_bot(args, cfg):
    """Answer commands sent to the Telegram bot (run on a schedule)."""
    from .notify import send_telegram
    from .telegram_bot import poll
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        raise ValueError("set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
    pf = _portfolio(args)
    ctx = {"cfg": cfg, "pf": pf, "sectors": None, "core_log": CORE_LOG,
           "trades_log": TRADES_LOG, "market_text": market_text,
           "portfolio_text": lambda: "YOUR PORTFOLIO\n" + _portfolio_text(pf, cfg),
           "dashboard": lambda: cmd_dashboard(argparse.Namespace(
               portfolio=args.portfolio, notify=True), cfg)}
    answered, ignored = poll(ctx, lambda text: send_telegram(finish(text)))
    # Counts only: replies can hold portfolio details and CI logs may be public.
    print(f"answered {answered} message(s), ignored {ignored}")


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

def _paper_step(cfg, m: dict, picks: list) -> str:
    """Paper-trade the short-term trades only (core ideas are long-term, not simulated)."""
    from .paper import record_equity, run
    pf, capital = _paper(cfg), cfg["paper"]["capital"]
    hist = dict(m["hist"])
    missing = [s for s in pf.symbols() if s not in hist]
    if missing:
        hist.update(data.fetch_history(missing, period="1y"))
    log = run(pf, picks, hist, capital)
    bench = m["bench"]
    row = record_equity(pf, hist, capital, None if bench is None else float(bench.iloc[-1]),
                        PAPER_EQUITY)
    return ("PAPER TRADES (short-term trades only)\n" +
            ("\n".join(f"- {x}" for x in log) or "- no changes") +
            f"\nPaper account ₹{row['equity']:,.0f} (cash ₹{row['cash']:,.0f}, "
            f"{row['equity'] / capital - 1:+.1%} since start)")


def cmd_paper(args, cfg):
    if args.paper_cmd == "run":
        cfg["news"]["enabled"] = cfg["events"]["enabled"] = False
        m = load_market(cfg)
        print(_paper_step(cfg, m, run_trades(m, cfg)["picks"]))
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
    picks = picks_history()
    if not picks.empty:
        picks["symbol"] = [f"{s} ({t})" for s, t in zip(picks["symbol"], picks["type"])]
        picks = picks.drop(columns="type")
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / "dashboard.html"
    out.write_text(build(holdings, x, equity, picks, cfg["paper"]["capital"]), encoding="utf-8")
    print(f"Dashboard written to {out.resolve()}")
    if getattr(args, "notify", False):
        from .notify import send_document
        send_document(out, caption="Dashboard - open in your browser")


def cmd_backtest(args, cfg):
    from .backtest import backtest, load_members
    from .market import VIX
    members = load_members(args.members) if args.members else None
    sectors = load_universe(cfg["universe"])
    syms = set(sectors) | ({s for s, _, _ in members} if members else set())
    hist = data.fetch_history(sorted(syms) + [BENCHMARK, VIX], period=f"{args.years + 2}y")
    bench = hist.pop(BENCHMARK)
    vix = hist.pop(VIX, None)
    vix = vix["Close"] if vix is not None and cfg["market"]["vix"] else None
    cutoff = bench.index[-1] - pd.DateOffset(years=args.years)
    res = backtest(hist, bench, cfg, members=members, vix=vix, start=cutoff)
    st = res["stats"]
    if not st.get("trades"):
        print("No trades met the rules in this period (the trade rules are strict by design).")
        return
    print(res["trades"].tail(20).to_string(index=False))
    print(f"\nShort-term trade rules, {st['start']} to {st['end']}:")
    print(f"  {st['trades']} trades (~{st['per_year']:.1f}/year), {st['win_rate']:.0%} winners, "
          f"avg {st['avg_r']:+.2f}R (win {st['avg_win_r']:+.2f}R, loss {st['avg_loss_r']:+.2f}R), "
          f"held {st['avg_days']:.0f} days on average")
    print(f"  exits: {st['exits']}")
    print(f"  account: total {st['total']:+.1%}, CAGR {st['cagr']:+.1%}, "
          f"max drawdown {st['max_dd']:.1%}  |  Nifty: total {st['nifty_total']:+.1%}, "
          f"CAGR {st['nifty_cagr']:+.1%}")
    if members:
        if res["missing_members"]:
            print(f"No price data for {len(res['missing_members'])} past members (likely "
                  f"delisted): {', '.join(res['missing_members'][:15])}")
    else:
        print("Uses current index members (survivorship bias: optimistic). "
              "Pass --members for historical membership.")
    print("Long-term core ideas aren't backtested: that needs historical fundamentals.")


def cmd_daily(args, cfg):
    """Market mood, trades, weekly core ideas, paper trades and portfolio in one message."""
    m = load_market(cfg)
    parts = [format_header(m["regime"])]
    trades = run_trades(m, cfg)
    parts.append(trades["text"])
    funds = None
    if args.core or core_due(cfg):
        funds = _FundCache()
        parts.append(run_core(m, cfg, funds)["text"])
    if cfg["paper"]["enabled"]:
        parts.append(_paper_step(cfg, m, trades["picks"]))
    pf = _portfolio(args)
    if pf.trades:
        fund_data = None
        if funds is not None:
            stocks = [s for s in pf.symbols() if not is_mf(s) and pf.kind(s) == "core"]
            fund_data = funds(stocks) if stocks else {}
        parts.append("YOUR PORTFOLIO\n" + _portfolio_text(pf, cfg, fund_data))
    text = finish("\n\n".join(parts))
    _save_report("daily", text)
    if not args.quiet:
        print(text)
    if args.notify:
        _notify(text)


# ---------------- parser ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nsebot", description="NSE screener and portfolio manager")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--portfolio", help="trade log CSV (default $NSEBOT_PORTFOLIO or portfolio.csv)")
    sub = p.add_subparsers(dest="command", required=True)

    for name, aliases, hlp, fn in (
            ("trades", ["scan"], "strict short-term breakout trades (0-2 a day)", cmd_trades),
            ("core", [], "long-term core ideas (quality, growth, value, momentum)", cmd_core)):
        s = sub.add_parser(name, aliases=aliases, help=hlp)
        s.add_argument("--universe",
                       help="nifty50|nifty100|nifty200|nifty500|midcap150|builtin|file:x.csv")
        s.add_argument("--no-news", action="store_true")
        s.add_argument("--no-events", action="store_true")
        s.add_argument("--notify", action="store_true", help="send to Telegram")
        s.set_defaults(fn=fn)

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
            t.add_argument("--kind", choices=("core", "trade"), default="core",
                           help="core = long-term holding, trade = short-term (default core)")
        t.set_defaults(fn=cmd_trade)

    tg = sub.add_parser("tag", help="mark a holding as core (long-term) or trade (short-term)")
    tg.add_argument("symbol")
    tg.add_argument("kind", choices=("core", "trade"))
    tg.set_defaults(fn=cmd_tag)

    lv = sub.add_parser("levels", help="set stop-loss/target on a holding")
    lv.add_argument("symbol")
    lv.add_argument("--stop", type=float)
    lv.add_argument("--target", type=float)
    lv.set_defaults(fn=cmd_levels)

    sub.add_parser("portfolio", help="holdings, P&L, XIRR, alerts").set_defaults(fn=cmd_portfolio)

    tx = sub.add_parser("tax", help="realised STCG/LTCG for a financial year")
    tx.add_argument("--fy", type=int, help="FY start year, e.g. 2026 for FY2026-27")
    tx.set_defaults(fn=cmd_tax)

    sub.add_parser("track", help="how past trades and core ideas have done").set_defaults(fn=cmd_track)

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

    pp = sub.add_parser("paper", help="paper-trade the short-term trades")
    psub = pp.add_subparsers(dest="paper_cmd", required=True)
    psub.add_parser("run")
    psub.add_parser("show")
    pp.set_defaults(fn=cmd_paper)

    db = sub.add_parser("dashboard", help="write reports/dashboard.html")
    db.add_argument("--notify", action="store_true", help="send it to Telegram as a file")
    db.set_defaults(fn=cmd_dashboard)

    bt = sub.add_parser("bot", help="answer commands sent to the Telegram bot")
    bt.set_defaults(fn=cmd_bot)

    b = sub.add_parser("backtest", help="test the short-term trade rules on past data")
    b.add_argument("--years", type=int, default=5)
    b.add_argument("--members", help="CSV of past index members: symbol,from,to")
    b.set_defaults(fn=cmd_backtest)

    d = sub.add_parser("daily", help="mood + trades + weekly core ideas + portfolio")
    d.add_argument("--notify", action="store_true")
    d.add_argument("--quiet", action="store_true",
                   help="don't print the report (for public CI logs); it's still saved")
    d.add_argument("--core", action="store_true",
                   help="include long-term ideas even if this week's were already sent")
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
