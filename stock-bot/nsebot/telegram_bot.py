"""Answer commands sent to the Telegram bot.

Run `python -m nsebot bot` every few minutes (the GitHub workflow does it every 15).
Each run reads the messages Telegram has queued (it keeps them for 24 hours),
answers the ones from your own chat, then tells Telegram they're done so they
aren't answered twice. Messages from anyone else are ignored.

Commands only report data. Nothing here places orders or changes your portfolio."""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

import pandas as pd
import requests

from . import data
from . import indicators as ind
from .universe import BENCHMARK

API = "https://api.telegram.org/bot{token}/{method}"
SYMBOL = re.compile(r"^[A-Z0-9&-]{2,20}$")

HELP = """Commands
/stock SYMBOL  - trend, fundamentals, checks, events, news and your holding
                 (or just send the symbol, e.g. TDPOWERSYS)
/portfolio     - your holdings, P&L and alerts
/market        - Nifty trend, India VIX, FII/DII flows
/ideas         - this week's long-term ideas and how they've moved
/trades        - the latest short-term trades
/dashboard     - the dashboard as a file to open in your browser
/help          - this list

Replies come within about 15-30 minutes: the bot checks for messages on a schedule.
Data only, not advice."""


# ---------------- Telegram API ----------------

def _call(method: str, **params) -> dict:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    r = requests.post(API.format(token=token, method=method), json=params, timeout=30)
    r.raise_for_status()
    return r.json()


def get_updates(offset: int | None = None) -> list[dict]:
    params = {"timeout": 0, "allowed_updates": ["message"]}
    if offset is not None:
        params["offset"] = offset
    return _call("getUpdates", **params).get("result", [])


def confirm(last_update_id: int) -> None:
    """Telegram drops every update up to this id once we ask for the next one."""
    _call("getUpdates", offset=last_update_id + 1, limit=1, timeout=0)


# ---------------- answers ----------------

def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:+.0%}"


def stock_report(symbol: str, cfg: dict, pf=None, sectors: dict | None = None) -> str:
    from .longterm import cheap_at_peak, quality_ok
    from .screener import setup_mask, signal_frame
    from .universe import company_name, load_universe

    symbol = symbol.upper()
    if sectors is None:
        sectors = load_universe("nifty500")
    hist = data.fetch_history([symbol, BENCHMARK], period="2y")
    df, bench = hist.get(symbol), hist.get(BENCHMARK)
    if df is None or len(df) < 30:
        return (f"Couldn't find NSE price data for {symbol}. Use the NSE symbol, "
                "e.g. HDFCBANK, TDPOWERSYS, M&M.")
    sector = sectors.get(symbol, "Unknown")
    name = company_name(symbol)
    c = df["Close"]
    last = float(c.iloc[-1])
    lines = [f"{symbol}" + (f" - {name}" if name else "") + f" ({sector})",
             f"Price {last:,.2f} ({c.iloc[-1] / c.iloc[-2] - 1:+.1%} on the day), "
             f"as of {c.index[-1]:%d %b}"]

    # Trend
    d50, d200 = ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    hi52 = df["High"].iloc[-252:].max()
    ret12 = c.iloc[-1] / c.iloc[-253] - 1 if len(c) > 253 else None
    rsi = ind.rsi(c).iloc[-1]
    if pd.notna(d200):
        state = ("uptrend" if last > d50 > d200 else
                 "downtrend" if last < d50 < d200 else "mixed")
        lines.append(f"Trend: {state} | 50-DMA {d50:,.0f} ({last / d50 - 1:+.0%}) | "
                     f"200-DMA {d200:,.0f} ({last / d200 - 1:+.0%})")
    lines.append(f"52-week high {hi52:,.0f} ({last / hi52 - 1:+.0%}) | 12m return "
                 f"{_pct(ret12)} | RSI {rsi:.0f}")

    # Fundamentals and the long-term quality gate
    f = data.fetch_fundamentals([symbol]).get(symbol)
    lines.append("")
    if f:
        de = f"{f['de'] / 100:.2f}" if f.get("de") is not None else "n/a"
        pe = f"{f['pe']:.0f}" if f.get("pe") else "n/a"
        roe = f"{f['roe']:.0%}" if f.get("roe") is not None else "n/a"
        lines.append(f"PE {pe} | ROE {roe} | Debt/equity {de} | Margin "
                     f"{'n/a' if f.get('margin') is None else format(f['margin'], '.0%')}")
        lines.append(f"Earnings {_pct(f.get('earnings_growth'))} y/y | Revenue "
                     f"{_pct(f.get('revenue_growth'))} | Market cap "
                     f"₹{f.get('mcap_cr') or 0:,.0f} cr")
        ok, why = quality_ok(f, sector, cfg)
        lines.append("Long-term quality check: " + ("PASSES" if ok else f"fails ({why})"))
        if cheap_at_peak(sector, f.get("pe"), f.get("earnings_growth")):
            lines.append("Note: low PE in a cyclical business - profits may be at a peak")
        eg = f.get("earnings_growth")
        if eg is not None and eg > 1:
            lines.append("Note: earnings jump is off a low base")
    else:
        lines.append("Fundamentals: not available from Yahoo")

    # Short-term setup
    if len(df) >= 260:
        sig = signal_frame(df, bench["Close"] if bench is not None else None, cfg)
        today = sig.iloc[[-1]]
        if bool(setup_mask(today, cfg).iloc[0]):
            lines.append("Short-term: breakout setup today (strength rank vs the market not checked)")
        else:
            r = today.iloc[0]
            lines.append(f"Short-term: no breakout setup (volume {r.vol_ratio:.1f}x normal, "
                         f"{'at' if r.breakout else 'not at'} a 52-week high)")

    # Events and news
    if cfg["events"]["enabled"]:
        from .events import corporate_events, event_warnings, fo_ban_list
        ev = event_warnings(symbol, corporate_events([symbol]), fo_ban_list(), 30)
        lines.append("Events (30 days): " + ("; ".join(ev) if ev else "none found"))
    if cfg["news"]["enabled"]:
        from .news import news_for
        n = news_for([symbol], use_claude=cfg["news"]["claude"])[symbol]
        lines.append("")
        if n["summary"]:
            lines.append(f"News: {n['summary']}")
        heads = n["headlines"][:3]
        lines += [f"- {h['title']}" for h in heads] or ["News: no notable headlines in 7 days"]
        lines += [f"Red flag: {t}" for t in n["flags"][:2]]

    # Your holding
    if pf is not None and pf.open_qty(symbol) > 0:
        h = pf.holdings({symbol: last}, {symbol: sector})
        h = h[h["symbol"] == symbol].iloc[0]
        lines += ["", f"You hold {h['qty']:g} ({pf.kind(symbol)}) at avg {h['avg_cost']:,.2f}: "
                      f"P&L ₹{h['pnl']:,.0f} ({h['pnl_pct']:+.1%})"]
        hist_one = {symbol: df}
        alerts = [a for a in pf.alerts(hist_one, {symbol: sector}, cfg,
                                       fundamentals={symbol: f} if f else None)
                  if symbol in a]
        lines += [f"- {a}" for a in alerts]
    return "\n".join(lines)


def ideas_report(log_path, latest_only=True) -> str:
    import csv
    from pathlib import Path
    path = Path(log_path)
    if not path.exists():
        return "No ideas logged yet."
    rows = list(csv.DictReader(path.open()))
    if not rows:
        return "No ideas logged yet."
    last = max(r["date"] for r in rows)
    rows = [r for r in rows if r["date"] == last] if latest_only else rows
    hist = data.fetch_history(sorted({r["symbol"] for r in rows}), period="1mo")
    out = [f"From {dt.date.fromisoformat(last):%a %d %b}:"]
    for r in rows:
        h = hist.get(r["symbol"])
        now = float(h["Close"].iloc[-1]) if h is not None and len(h) else None
        price = float(r["price"])
        move = f"now {now:,.2f} ({now / price - 1:+.1%})" if now else "no price now"
        extra = f" | stop {float(r['stop']):,.2f}, target {float(r['target']):,.2f}" \
            if r.get("stop") else ""
        out.append(f"- {r['symbol']}: {price:,.2f} then, {move}{extra}")
    return "\n".join(out)


def answer(text: str, ctx: dict) -> str:
    """Reply to one message. ctx holds cfg, portfolio and the callables for big views."""
    words = text.strip().split()
    if not words:
        return HELP
    cmd = words[0].lower().split("@")[0]       # "/stock@MyBot" in group chats
    arg = words[1].upper() if len(words) > 1 else ""
    if cmd in ("/start", "/help", "help"):
        return HELP
    if cmd == "/stock":
        if not arg:
            return "Which stock? e.g. /stock TDPOWERSYS"
        return stock_report(arg, ctx["cfg"], ctx["pf"], ctx.get("sectors"))
    if cmd == "/portfolio":
        return ctx["portfolio_text"]() if ctx["pf"].trades else "No portfolio loaded."
    if cmd == "/market":
        return ctx["market_text"]()
    if cmd == "/ideas":
        return "LONG-TERM IDEAS\n" + ideas_report(ctx["core_log"])
    if cmd == "/trades":
        return "SHORT-TERM TRADES\n" + ideas_report(ctx["trades_log"]) + \
            "\n(Days with no trade aren't listed.)"
    if cmd == "/dashboard":
        ctx["dashboard"]()
        return ""
    if len(words) == 1 and SYMBOL.match(words[0].upper()) and not cmd.startswith("/"):
        return stock_report(words[0].upper(), ctx["cfg"], ctx["pf"], ctx.get("sectors"))
    return "Sorry, I only understand commands.\n\n" + HELP


def poll(ctx: dict, send) -> tuple[int, int]:
    """Answer queued messages from the owner's chat. Returns (answered, ignored)."""
    owner = str(os.environ["TELEGRAM_CHAT_ID"])
    updates = get_updates()
    if not updates:
        return 0, 0
    answered = ignored = 0
    try:
        for u in updates:
            msg = u.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != owner or not msg.get("text"):
                ignored += 1
                continue
            try:
                reply = answer(msg["text"], ctx)
            except Exception as e:  # one bad request shouldn't block the rest
                print(f"[bot] failed to answer a message: {e.__class__.__name__}: {e}",
                      file=sys.stderr)
                reply = "Sorry, something went wrong getting that. Try again later."
            if reply:
                send(reply)
            answered += 1
    finally:
        confirm(max(u["update_id"] for u in updates))
    return answered, ignored
