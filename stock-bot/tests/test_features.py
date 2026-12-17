import datetime as dt
import hashlib

import pandas as pd
import pytest

from nsebot import cli, data, events, funds, market, news, paper, zerodha
from nsebot.backtest import backtest
from nsebot.config import load_config
from nsebot.dashboard import build
from nsebot.portfolio import Portfolio, xirr
from nsebot.screener import Pick

from test_nsebot import _funds, make_breakout, make_ohlcv, steady_bench

TRADEBOOK = """symbol,isin,trade_date,exchange,segment,series,trade_type,auction,quantity,price,trade_id,order_id,order_execution_time
INFY,INE009A01021,2025-01-10,NSE,EQ,EQ,buy,false,6,1500,1,O1,2025-01-10T10:00:00
INFY,INE009A01021,2025-01-10,NSE,EQ,EQ,buy,false,4,1510,2,O1,2025-01-10T10:00:01
TCS,INE467B01029,2026-02-03,NSE,EQ,EQ,buy,false,5,4000,3,O2,2026-02-03T11:00:00
TCS,INE467B01029,2026-02-03,NSE,EQ,EQ,sell,false,5,4050,4,O3,2026-02-03T14:00:00
INFY,INE009A01021,2026-03-01,NSE,EQ,EQ,sell,false,4,1800,5,O4,2026-03-01T10:00:00
NIFTY26MARFUT,,2026-03-01,NFO,FO,,buy,false,75,22000,6,O5,2026-03-01T10:00:00
WIPRO,INE075A01022,2026-03-02,NSE,EQ,EQ,sell,false,10,300,7,O6,2026-03-02T10:00:00
"""


@pytest.fixture
def cfg():
    return load_config("nope.toml")


def test_tradebook_import_merges_fills_and_is_idempotent(tmp_path):
    f = tmp_path / "tb.csv"
    f.write_text(TRADEBOOK)
    pf = Portfolio(tmp_path / "p.csv")
    res = zerodha.import_tradebook(pf, f)
    assert res["added"] == 4                      # O1 (2 fills), O2, O3, O4; F&O skipped
    assert len(res["errors"]) == 1 and "WIPRO" in res["errors"][0]  # sold without a buy
    assert pf.open_qty("INFY") == 6
    infy_buy = next(t for t in pf.trades if t["note"] == "zerodha:O1")
    assert float(infy_buy["price"]) == pytest.approx(1504)
    again = zerodha.import_tradebook(Portfolio(tmp_path / "p.csv"), f)
    assert again["added"] == 0 and again["skipped"] == 4
    rep = Portfolio(tmp_path / "p.csv").tax_report(2025)
    assert rep["intraday"] == pytest.approx(250)  # TCS same-day round trip
    assert rep["stcg"] == 0 and rep["ltcg"] == pytest.approx(4 * (1800 - 1504))


def test_tradebook_rejects_other_csv(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="not a Zerodha tradebook"):
        zerodha.read_tradebook(f)


def test_kite_session_checksum_and_reconcile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sent = {}

    class R:
        status_code = 200

        def json(self):
            return {"status": "success", "data": {"access_token": "tok"}}

    def fake_post(url, data, **kw):
        sent.update(data)
        return R()

    monkeypatch.setattr(zerodha.requests, "post", fake_post)
    k = zerodha.Kite(api_key="key", access_token=None)
    assert k.create_session("req", api_secret="sec") == "tok"
    assert sent["checksum"] == hashlib.sha256(b"keyreqsec").hexdigest()
    assert zerodha.load_token() == "tok"

    pf = Portfolio(tmp_path / "p.csv")
    pf.add("BUY", "INFY", 10, 1500)
    pf.add("BUY", "ITC", 5, 400)
    holdings = [{"tradingsymbol": "INFY", "exchange": "NSE", "quantity": 12, "t1_quantity": 0,
                 "average_price": 1550, "last_price": 1600},
                {"tradingsymbol": "SBIN-BE", "exchange": "NSE", "quantity": 3, "t1_quantity": 2,
                 "average_price": 800, "last_price": 820}]
    lines = zerodha.reconcile(pf, holdings, apply=True)
    assert len(lines) == 3
    assert pf.open_qty("INFY") == 12 and pf.open_qty("SBIN") == 5
    # sold outside the log: no sale price from Kite, so it's flagged, not guessed
    assert pf.open_qty("ITC") == 5 and any("ITC" in x and "skipped" in x for x in lines)


RSS_XML = b"""<?xml version="1.0"?><rss><channel>
<item><title>Infosys wins large deal from European bank</title><pubDate>%s</pubDate><link>a</link></item>
<item><title>SEBI order against promoter of XYZ; shares plunge</title><pubDate>%s</pubDate><link>b</link></item>
<item><title>DLF Share Price, Stock Price Today - NSE/BSE Live - NDTV Profit</title><pubDate>%s</pubDate><link>q</link></item>
<item><title>Very old story</title><pubDate>Mon, 01 Jan 2024 10:00:00 GMT</pubDate><link>c</link></item>
</channel></rss>"""


def test_news_parsing_and_flags(monkeypatch):
    now = dt.datetime.now(dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT").encode()

    class R:
        content = RSS_XML % (now, now, now)

        def raise_for_status(self):
            pass

    monkeypatch.setattr(news.requests, "get", lambda *a, **k: R())
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = news.news_for(["INFY"])["INFY"]
    assert len(out["headlines"]) == 2  # quote page and old story filtered out
    assert out["flags"] == ["SEBI order against promoter of XYZ; shares plunge"]
    assert out["summary"] is None      # no key -> no Claude call


def test_news_keeps_only_headlines_about_the_company(monkeypatch):
    from nsebot import universe
    universe._parse_csv("Company Name,Industry,Symbol\nTD Power Systems Ltd.,Capital Goods,TDPOWERSYS\n")
    now = dt.datetime.now(dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    items = "".join(f"<item><title>{t}</title><pubDate>{now}</pubDate></item>" for t in (
        "Cupid joins the F&amp;O segment - Kotak Neo",
        "TD Power Systems bags Rs 300 cr order - ET",
        "Stocks to watch: TDPOWERSYS, others - Mint"))
    seen = {}

    class R:
        content = f"<rss><channel>{items}</channel></rss>".encode()

        def raise_for_status(self):
            pass

    def get(url, **k):
        seen["url"] = url
        return R()

    monkeypatch.setattr(news.requests, "get", get)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    titles = [h["title"] for h in news.news_for(["TDPOWERSYS"])["TDPOWERSYS"]["headlines"]]
    assert titles == ["TD Power Systems bags Rs 300 cr order - ET",
                      "Stocks to watch: TDPOWERSYS, others - Mint"]
    assert "TD%20Power%20Systems" in seen["url"]
    assert news.short_name("Bank of India") == "Bank of India"


def test_events_and_market_lines():
    ban = "Securities in Ban For Trade Date 15-DEC-2026:\n1,RBLBANK\n2,M&M\n"
    banned = events.parse_ban_csv(ban)
    assert banned == {"RBLBANK", "M&M"}
    today = dt.date(2026, 12, 15)
    ev = {"INFY": {"results": dt.date(2026, 12, 20), "ex_dividend": dt.date(2027, 3, 1)}}
    w = events.event_warnings("INFY", ev, banned, today=today)
    assert len(w) == 1 and "results due" in w[0]
    assert "F&O ban" in events.event_warnings("M&M", {}, banned, today=today)[0]

    vix = pd.DataFrame({"Close": [15.0] * 10 + [21.0]})
    assert market.vix_line(vix) == "India VIX 21.0 (+40% in a week): nervous - use smaller positions"
    rows = [{"category": "FII/FPI", "date": "15-Dec-2026", "netValue": "-1,234.5"},
            {"category": "DII", "date": "15-Dec-2026", "netValue": "2000"}]
    line = market.flows_line(rows)
    assert "FII sold ₹1,234 cr" in line and "DII bought ₹2,000 cr" in line


def test_xirr_known_value():
    r = xirr([(dt.date(2025, 1, 1), -100), (dt.date(2026, 1, 1), 110)])
    assert r == pytest.approx(0.10, abs=1e-4)
    assert xirr([(dt.date(2025, 1, 1), -100)]) is None


def test_sip_backfill_and_mf_in_holdings(tmp_path, cfg):
    navs = pd.Series(100.0 + pd.RangeIndex(400) * 0.05,
                     index=pd.bdate_range("2025-06-02", periods=400))
    pf = Portfolio(tmp_path / "p.csv")
    added = funds.record_sip(pf, "122639", 5000, 5, dt.date(2025, 7, 1),
                             end=dt.date(2026, 1, 31), navs=navs, name="Test Fund")
    assert len(added) == 7  # Jul..Jan
    again = funds.record_sip(pf, "122639", 5000, 5, dt.date(2025, 7, 1),
                             end=dt.date(2026, 1, 31), navs=navs, name="Test Fund")
    assert again == []
    hist = {"MF122639": pd.DataFrame({"Open": navs, "High": navs, "Low": navs,
                                      "Close": navs, "Volume": 0})}
    h = pf.holdings({"MF122639": float(navs.iloc[-1])}, {"MF122639": "Mutual Fund"})
    assert h["invested"].iloc[0] == pytest.approx(35000, rel=1e-3)
    alerts = pf.alerts(hist, {"MF122639": "Mutual Fund"}, cfg, today=dt.date(2025, 12, 15))
    assert all(a.startswith("TAX MF122639") for a in alerts)  # no weight/stop alerts on funds
    assert pf.xirr(float(h["value"].sum()), today=dt.date(2026, 12, 15)) > 0


def _pick(sym, close, stop, target, qty=10):
    return Pick(sym, "IT", close, 80, stop, target, qty)


def test_paper_exits_and_entries(tmp_path):
    idx = pd.bdate_range("2026-12-01", periods=5)
    bars = pd.DataFrame({"Open": [100, 101, 103, 104, 110], "High": [101, 102, 104, 111, 112],
                         "Low": [99, 100, 102, 103, 109], "Close": [100, 101, 103, 110, 111],
                         "Volume": 1}, index=idx)
    pf = Portfolio(tmp_path / "paper.csv")
    log = paper.run(pf, [_pick("AAA", 100, 95, 108)], {"AAA": bars}, 100000,
                    today=dt.date(2026, 12, 1))
    assert log[0].startswith("BOUGHT AAA")
    log = paper.run(pf, [], {"AAA": bars}, 100000, today=dt.date(2026, 12, 5))
    assert log[0].startswith("SOLD AAA") and "(target)" in log[0]
    assert paper.cash(pf, 100000) > 100000
    gap = pd.DataFrame({"Open": [90], "High": [91], "Low": [89], "Close": [90], "Volume": 1},
                       index=[pd.Timestamp("2026-12-08")])
    assert paper.first_exit(gap, 95, 108) == (dt.date(2026, 12, 8), 90.0, "stop (gap)")
    row = paper.record_equity(pf, {"AAA": bars}, 100000, 24000, tmp_path / "eq.csv",
                              today=dt.date(2026, 12, 5))
    assert row["equity"] == row["cash"]


def test_backtest_members(cfg):
    sectors = {f"UP{i}": f"S{i}" for i in range(10)}
    hist = {s: make_ohlcv(0.0012, seed=i) for i, s in enumerate(sectors)}
    hist["A"], hist["B"] = make_breakout(seed=21, ago=80), make_breakout(seed=31, ago=80)
    bench = steady_bench()
    members = [("A", pd.Timestamp("2000-01-01"), pd.Timestamp.max),
               ("GONE", pd.Timestamp("2000-01-01"), pd.Timestamp("2025-01-01"))]
    members += [(s, pd.Timestamp("2000-01-01"), pd.Timestamp.max) for s in sectors]
    res = backtest(hist, bench, cfg, members=members)
    assert set(res["trades"]["symbol"]) == {"A"}          # B was never an index member
    assert res["missing_members"] == ["GONE"]
    assert backtest(hist, bench, cfg)["stats"]["trades"] == 2


def test_dashboard_html():
    holdings = pd.DataFrame([{"symbol": "INFY", "sector": "IT", "qty": 10, "avg_cost": 1500,
                              "ltp": 1600, "invested": 15000, "value": 16000, "pnl": 1000,
                              "pnl_pct": 1000 / 15000, "weight": 1.0}])
    eq = pd.DataFrame({"date": ["2026-12-01", "2026-12-02", "2026-12-03"],
                       "equity": [500000, 505000, 503000], "nifty": [24000, 24100, 23900]})
    picks = pd.DataFrame([{"date": "2026-11-01", "symbol": "TCS", "entry": 4000,
                           "exit_or_now": 4400, "ret": 0.1, "outcome": "target"},
                          {"date": "2026-11-02", "symbol": "<b>X</b>", "entry": 100,
                           "exit_or_now": 95, "ret": -0.05, "outcome": "stopped"}])
    html = build(holdings, 0.12, eq, picks, 500000)
    assert html.startswith("<!DOCTYPE html>") and html.count("<svg") == 3
    assert "&lt;b&gt;X&lt;/b&gt;" in html and "<b>X</b>" not in html  # escaped
    assert "prefers-color-scheme:dark" in html


def test_cli_new_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.toml").write_text(
        "[news]\nenabled = false\n[events]\nenabled = false\n"
        "[market]\nvix = false\nfii_dii = false\n")
    sectors = {f"UP{i}": f"S{i}" for i in range(10)} | {"INFY": "IT", "BRK": "Auto"}
    allh = {s: make_ohlcv(0.0012, seed=i) for i, s in enumerate(sectors)}
    allh["BRK"] = make_breakout()
    allh["^NSEI"] = steady_bench()
    monkeypatch.setattr(cli, "load_universe", lambda name: dict(sectors))
    monkeypatch.setattr(data, "fetch_history",
                        lambda syms, period="2y", use_cache=True: {s: allh[s] for s in syms if s in allh})
    monkeypatch.setattr(data, "fetch_fundamentals", _funds(set(sectors)))
    navs = pd.Series(50.0, index=pd.bdate_range("2025-01-01", "2026-12-15"))
    monkeypatch.setattr(funds, "nav_history", lambda code: ("Test Fund Direct Growth", navs))

    (tmp_path / "tb.csv").write_text(TRADEBOOK)
    assert cli.main(["import-zerodha", "tb.csv"]) == 0
    assert "Imported 4 orders" in capsys.readouterr().out
    assert cli.main(["mf", "buy", "122639", "10000", "--date", "2026-01-05"]) == 0
    assert cli.main(["mf", "sip", "122639", "2000", "--day", "5", "--from", "2026-02-01",
                     "--to", "2026-06-30"]) == 0
    assert cli.main(["portfolio"]) == 0
    out = capsys.readouterr().out
    assert "MF122639" in out and "XIRR" in out and "Test Fund" in out
    assert cli.main(["daily"]) == 0
    out = capsys.readouterr().out
    assert "PAPER TRADES" in out and "BOUGHT BRK" in out and "YOUR PORTFOLIO" in out
    paper_pf = Portfolio("paper_trades.csv")
    assert paper_pf.kind("BRK") == "trade"
    assert cli.main(["paper", "show"]) == 0
    assert cli.main(["core"]) == 0
    assert "LONG-TERM" in capsys.readouterr().out
    assert cli.main(["dashboard"]) == 0
    html = (tmp_path / "reports" / "dashboard.html").read_text()
    assert "BRK (trade)" in html and "(core)" in html
    assert cli.main(["backtest", "--years", "1"]) == 0
    assert "No trades met the rules" in capsys.readouterr().out  # only today's breakout


def _holdings_xlsx(path, as_on, equity, funds):
    """A workbook laid out like a Zerodha Console holdings export (made-up data)."""
    from openpyxl import Workbook
    wb = Workbook()
    eq = wb.active
    eq.title = "Equity"
    eq["B7"], eq["C7"] = "Client ID", "XX0000"
    eq["B11"] = f"Equity Holdings Statement as on {as_on}"
    eq.append([])
    hdr = ["Symbol", "ISIN", "Sector", "Quantity Available", "Quantity Discrepant",
           "Quantity Long Term", "Quantity Pledged (Margin)", "Quantity Pledged (Loan)",
           "Average Price", "Previous Closing Price", "Unrealized P&L", "Unrealized P&L Pct."]
    for col, h in enumerate(hdr, start=2):
        eq.cell(row=23, column=col, value=h)
    for i, row in enumerate(equity):
        for col, v in enumerate(row, start=2):
            eq.cell(row=24 + i, column=col, value=v)
    mf = wb.create_sheet("Mutual Funds")
    mf["B11"] = f"Mutual Funds Holdings Statement as on {as_on}"
    mhdr = ["Symbol", "ISIN", "Instrument Type", "Quantity Available", "Quantity Discrepant",
            "Quantity Pledged (Margin)", "Quantity Pledged (Loan)", "Average Price",
            "Previous Closing Price", "Unrealized P&L", "Unrealized P&L Pct."]
    for col, h in enumerate(mhdr, start=2):
        mf.cell(row=23, column=col, value=h)
    for i, row in enumerate(funds):
        for col, v in enumerate(row, start=2):
            mf.cell(row=24 + i, column=col, value=v)
    wb.create_sheet("Combined")["B11"] = "Combined Holdings Statement"
    wb.save(path)


def test_holdings_statement_import_and_update(tmp_path):
    f1 = tmp_path / "h1.xlsx"
    _holdings_xlsx(f1, "2026-12-15",
                   [["AAA", "INE000", "IT", 10, 0, 4, 0, 0, 100, 120, 200, 20],
                    ["BBB", "INE001", "ENERGY", 5, 0, 0, 0, 0, 50, 45, -25, -10]],
                   [["SOME FUND - DIRECT PLAN", "INF999", "Equity", 12.5, 0, 0, 0, 40, 44, 50, 10]])
    pf = Portfolio(tmp_path / "p.csv")
    seen = []
    res = zerodha.import_holdings(pf, f1, resolver=lambda isin, name: seen.append(name) or "123456")
    assert res["date"] == dt.date(2026, 12, 15) and not res["errors"]
    assert seen == ["SOME FUND - DIRECT PLAN"]
    assert pf.open_qty("AAA") == 10 and pf.open_qty("BBB") == 5 and pf.open_qty("MF123456") == 12.5
    lots = pf.replay()[0]["AAA"]
    assert sorted(lot.date for lot in lots) == [dt.date(2025, 12, 14), dt.date(2026, 12, 15)]
    assert sum(lot.qty for lot in lots if lot.date.year == 2025) == 4  # long-term shares
    assert pf.xirr(1000.0) is None and not pf.dates_known()

    # Same file again changes nothing; a newer statement adds only the differences.
    assert zerodha.import_holdings(pf, f1, resolver=lambda *a: "123456")["changes"] == []
    f2 = tmp_path / "h2.xlsx"
    _holdings_xlsx(f2, "2027-01-10",
                   [["AAA", "INE000", "IT", 15, 0, 4, 0, 0, 110, 130, 300, 18]],
                   [["SOME FUND - DIRECT PLAN", "INF999", "Equity", 12.5, 0, 0, 0, 40, 46, 75, 15]])
    res = zerodha.import_holdings(pf, f2, fund_codes={"INF999": "123456"},
                                  resolver=lambda *a: pytest.fail("should use the given code"))
    assert pf.open_qty("AAA") == 15
    new = [t for t in pf.trades if t["date"] == "2027-01-10" and t["symbol"] == "AAA"]
    assert float(new[0]["price"]) == pytest.approx((15 * 110 - 10 * 100) / 5)  # cost of new shares
    assert res["not_in_file"] == ["BBB"]   # flagged, not sold automatically


def test_holdings_statement_unresolved_fund(tmp_path):
    f = tmp_path / "h.xlsx"
    _holdings_xlsx(f, "2026-12-15", [["AAA", "INE000", "IT", 1, 0, 0, 0, 0, 100, 120, 20, 20]],
                   [["SOME FUND", "INF999", "Equity", 1, 0, 0, 0, 40, 44, 4, 10]])
    res = zerodha.import_holdings(Portfolio(tmp_path / "p.csv"), f, resolver=lambda *a: None)
    assert "--mf-code INF999=<code>" in res["errors"][0]


def test_telegram_bot_answers_owner_only(tmp_path, monkeypatch, cfg):
    from nsebot import telegram_bot as tb
    cfg["news"]["enabled"] = cfg["events"]["enabled"] = False
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    allh = {"BRK": make_breakout(), "^NSEI": steady_bench()}
    monkeypatch.setattr(data, "fetch_history",
                        lambda syms, period="2y", use_cache=True: {s: allh[s] for s in syms if s in allh})
    monkeypatch.setattr(data, "fetch_fundamentals", _funds({"BRK"}))
    pf = Portfolio(tmp_path / "p.csv")
    pf.add("BUY", "BRK", 10, 100, date=dt.date(2026, 1, 5))
    log = tmp_path / "core_log.csv"
    log.write_text("date,symbol,price,stop,target,score\n2026-12-14,BRK,150,,,70\n")
    calls, sent, dashboards = [], [], []
    updates = [{"update_id": 7, "message": {"chat": {"id": 42}, "text": "/stock brk"}},
               {"update_id": 8, "message": {"chat": {"id": 99}, "text": "/portfolio"}},
               {"update_id": 9, "message": {"chat": {"id": 42}, "text": "BRK"}},
               {"update_id": 10, "message": {"chat": {"id": 42}, "text": "/ideas"}},
               {"update_id": 11, "message": {"chat": {"id": 42}, "text": "/stock NOPE"}},
               {"update_id": 12, "message": {"chat": {"id": 42}, "text": "what's up?"}},
               {"update_id": 13, "message": {"chat": {"id": 42}, "text": "/dashboard"}}]

    def call(method, **params):
        calls.append(params)
        return {"result": updates if "offset" not in params else []}

    monkeypatch.setattr(tb, "_call", call)
    ctx = {"cfg": cfg, "pf": pf, "sectors": {"BRK": "Auto"}, "core_log": log,
           "trades_log": tmp_path / "none.csv", "market_text": lambda: "m",
           "portfolio_text": lambda: "p", "dashboard": lambda: dashboards.append(1)}
    assert tb.poll(ctx, sent.append) == (6, 1)
    assert calls[-1]["offset"] == 14                    # all confirmed, incl. the stranger's
    stock = sent[0]
    assert stock.startswith("BRK") and "Long-term quality check: PASSES" in stock
    assert "breakout setup today" in stock and "You hold 10 (core)" in stock
    assert sent[1] == stock                             # a bare symbol works too
    assert "BRK: 150.00 then" in sent[2]
    assert "Couldn't find NSE price data for NOPE" in sent[3]
    assert sent[4].startswith("Sorry, I only understand commands")
    assert dashboards == [1] and len(sent) == 5         # dashboard sends a file, no text
    assert "p" not in [s for s in sent]                 # stranger got nothing
