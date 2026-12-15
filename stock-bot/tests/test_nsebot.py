import datetime as dt

import numpy as np
import pandas as pd
import pytest

from nsebot import cli, data
from nsebot import indicators as ind
from nsebot.backtest import backtest
from nsebot.config import load_config
from nsebot.portfolio import Portfolio
from nsebot.screener import market_regime, run_trade_scan
from nsebot import longterm

DAYS = 600


def make_ohlcv(drift: float, seed: int, vol: float = 0.012, start=100.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-12-14", periods=DAYS)
    close = start * np.exp(np.cumsum(drift + vol * rng.standard_normal(DAYS)))
    high = close * (1 + np.abs(rng.normal(0, 0.006, DAYS)))
    low = close * (1 - np.abs(rng.normal(0, 0.006, DAYS)))
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close,
                         "Volume": rng.integers(2_000_000, 4_000_000, DAYS)}, index=idx)


def make_breakout(seed: int = 7, base_days: int = 30, start=100.0, ago: int = 0) -> pd.DataFrame:
    """Strong uptrend, then a quiet 30-day base, then a high-volume breakout `ago` bars
    before the end (0 = today), then a steady climb."""
    df = make_ohlcv(0.007, seed, vol=0.004, start=start / 20)
    n = len(df)
    b = n - 1 - ago
    peak = df["High"].iloc[: b - base_days].max()
    rng = np.random.default_rng(seed + 1)
    level = peak * 0.95
    for i in range(b - base_days, b):
        c = level * (1 + rng.uniform(-0.01, 0.01))
        df.iloc[i, :4] = [c, c * 1.005, c * 0.995, c]
    c = peak * 1.03
    df.iloc[b, :4] = [level, c * 1.002, level * 0.998, c]
    df.iloc[b, 4] = 12_000_000
    for i in range(b + 1, n):
        c *= 1.004
        df.iloc[i, :4] = [c, c * 1.003, c * 0.997, c]
    return df


def steady_bench(drift=0.0006, start=20000.0) -> pd.DataFrame:
    return make_ohlcv(drift, seed=999, vol=0.001, start=start)


@pytest.fixture
def market():
    sectors = {f"UP{i}": ("IT" if i < 4 else f"S{i}") for i in range(8)}
    sectors.update({f"DOWN{i}": "Metals" for i in range(4)})
    sectors["BRK"] = "Capital Goods"
    hist = {s: make_ohlcv(0.0012 + 0.0001 * i, seed=i) for i, s in enumerate(sectors) if s.startswith("UP")}
    hist.update({s: make_ohlcv(-0.001, seed=100 + i) for i, s in enumerate(sectors) if s.startswith("DOWN")})
    hist["BRK"] = make_breakout()
    sectors["OLD"] = "Chemicals"
    hist["OLD"] = make_breakout(seed=21, ago=80)
    return sectors, hist, steady_bench()


@pytest.fixture
def cfg():
    return load_config("does-not-exist.toml")


def test_indicators_ranges():
    df = make_ohlcv(0.001, 1)
    r = ind.rsi(df["Close"]).dropna()
    assert r.between(0, 100).all()
    assert (ind.atr(df).dropna() > 0).all()


def test_trade_scan_finds_only_the_breakout(market, cfg):
    sectors, hist, bench = market
    picks, info = run_trade_scan(hist, sectors, bench["Close"], cfg, vix=13.0)
    assert [p.symbol for p in picks] == ["BRK"]
    p = picks[0]
    assert info["market_ok"] and info["setups"] == 1
    assert p.stop < p.close < p.target
    assert p.target - p.close == pytest.approx(3 * (p.close - p.stop), abs=0.05)
    assert p.qty * (p.close - p.stop) <= cfg["risk"]["capital"] * cfg["risk"]["risk_per_trade"] + 1


def test_trade_scan_stands_aside_in_bad_market(market, cfg):
    sectors, hist, bench = market
    picks, info = run_trade_scan(hist, sectors, bench["Close"], cfg, vix=25.0)
    assert picks == [] and not info["market_ok"] and "VIX" in info["why_not"]
    falling = make_ohlcv(-0.0008, seed=999, vol=0.001, start=20000)["Close"]
    picks, info = run_trade_scan(hist, sectors, falling, cfg, vix=12.0)
    assert picks == [] and "uptrend" in info["why_not"]
    assert info["setups"] == 1  # the setup was seen, just not taken


def test_trade_scan_needs_volume(market, cfg):
    sectors, hist, bench = market
    hist = dict(hist)
    quiet = hist["BRK"].copy()
    quiet.iloc[-1, 4] = 3_000_000
    hist["BRK"] = quiet
    assert run_trade_scan(hist, sectors, bench["Close"], cfg)[0] == []


def _funds(good: set[str]):
    def fn(syms):
        return {s: ({"pe": 25, "roe": 0.22, "de": 20, "earnings_growth": 0.15,
                     "revenue_growth": 0.12, "margin": 0.18} if s in good else
                    {"pe": 25, "roe": 0.05, "de": 20, "earnings_growth": 0.1,
                     "revenue_growth": 0.1, "margin": 0.1}) for s in syms}
    return fn


def test_core_scan_quality_and_sector_cap(market, cfg):
    sectors, hist, _ = market
    good = {"UP0", "UP1", "UP2", "UP3", "UP5", "DOWN0"}
    picks, info = longterm.run_core_scan(hist, sectors, cfg, _funds(good))
    syms = [p.symbol for p in picks]
    assert syms and set(syms) <= good - {"DOWN0"}          # quality gate, and no downtrends
    assert sum(p.sector == "IT" for p in picks) <= cfg["core"]["max_per_sector"]
    for p in picks:
        assert p.zone_low <= p.close <= p.zone_high
    assert info["shortlist"] >= len(picks)


def test_core_scan_caps_growth_and_flags_cyclicals(market, cfg):
    sectors, hist, _ = market
    sectors = dict(sectors, UP5="Oil Gas & Consumable Fuels")
    base = {"pe": 25, "roe": 0.2, "de": 20, "earnings_growth": 0.2, "revenue_growth": 0.1,
            "margin": 0.15}
    special = {"UP1": dict(base, earnings_growth=116.0),           # tiny year-ago profit
               "UP5": dict(base, pe=4, earnings_growth=2.0)}       # refiner at peak margins
    fn = lambda syms: {s: special.get(s, base) for s in syms}
    cfg["core"]["top_n"] = 20
    cfg["core"]["max_per_sector"] = 20
    picks = {p.symbol: p for p in longterm.run_core_scan(hist, sectors, cfg, fn)[0]}
    assert "(low base)" in " ".join(picks["UP1"].reasons)
    assert any("low base" in w for w in picks["UP1"].warnings)
    assert any("cyclical" in w for w in picks["UP5"].warnings)
    assert not any("cyclical" in w for w in picks["UP2"].warnings)
    # +11600% counts the same as +100%: it can't outrank everything on growth alone
    capped = dict(special, UP1=dict(base, earnings_growth=1.0))
    same = {p.symbol: p.score for p in longterm.run_core_scan(
        hist, sectors, cfg, lambda syms: {s: capped.get(s, base) for s in syms})[0]}
    assert same["UP1"] == picks["UP1"].score


def test_core_scan_rejects_missing_fundamentals(market, cfg):
    sectors, hist, _ = market
    picks, info = longterm.run_core_scan(hist, sectors, cfg, lambda syms: {})
    assert picks == [] and info["missing"] == info["shortlist"]


def test_regime(market):
    assert "UPTREND" in market_regime(market[2]["Close"])


def test_core_due(tmp_path, monkeypatch, cfg):
    monkeypatch.chdir(tmp_path)
    tue = dt.date(2026, 12, 15)
    assert cli.core_due(cfg, tue)
    cfg["core"]["weekday"] = 3
    assert not cli.core_due(cfg, tue)                     # before Thursday
    cfg["core"]["weekday"] = 0
    cli.REPORTS.mkdir()
    cli.CORE_LOG.write_text("date,symbol,price,stop,target,score\n2026-12-14,UP1,100,,,80\n")
    assert not cli.core_due(cfg, tue)                     # already ran this week
    assert cli.core_due(cfg, dt.date(2026, 12, 21))


def test_kind_defaults_and_tagging(tmp_path):
    f = tmp_path / "p.csv"
    f.write_text("date,symbol,side,qty,price,fees,stop,target,note\n"
                 "2026-12-15,HDFCBANK,BUY,9.0,734.0,0.0,,,zerodha-holdings\n"
                 "2025-12-14,NLCINDIA,BUY,10.0,82.9,0.0,,,zerodha-holdings\n")
    pf = Portfolio(f)
    assert pf.kind("HDFCBANK") == pf.kind("NLCINDIA") == "core"
    pf.add("BUY", "TCS", 1, 4000, date=dt.date(2026, 12, 1), kind="trade")
    pf.set_kind("NLCINDIA", "trade")
    pf = Portfolio(f)
    assert pf.kind("TCS") == "trade" and pf.kind("NLCINDIA") == "trade"
    assert pf.kind("HDFCBANK") == "core"
    with pytest.raises(ValueError):
        pf.set_kind("NOPE", "core")


def test_core_checks_and_tax_reminders(tmp_path, cfg):
    pf = Portfolio(tmp_path / "p.csv")
    pf.add("BUY", "SLUMP", 10, 200, date=dt.date(2025, 6, 1))
    pf.add("BUY", "GOOD", 10, 100, date=dt.date(2026, 1, 1))
    pf.add("BUY", "SWING", 10, 100, date=dt.date(2026, 11, 1), kind="trade")
    hist = {"SLUMP": make_ohlcv(-0.002, 5, vol=0.003, start=300),
            "GOOD": make_ohlcv(0.001, 6, vol=0.003, start=100),
            "SWING": make_ohlcv(0.0, 8, vol=0.002, start=100)}
    sectors = {"SLUMP": "Metals", "GOOD": "IT", "SWING": "IT"}
    bad = {"GOOD": {"roe": 0.05, "de": 20, "earnings_growth": -0.3}}
    alerts = pf.alerts(hist, sectors, cfg, fundamentals=bad, today=dt.date(2026, 12, 15))
    text = "\n".join(alerts)
    assert "REVIEW SLUMP" in text and "200-day" in text
    assert "QUALITY GOOD" in text
    assert "SWING" not in text or "TRAIL" in text           # no core checks on a trade
    assert "TAX GOOD" in text and "turn long-term" in text  # 348 days old, in profit
    feb = pf.alerts(hist, sectors, cfg, today=dt.date(2027, 2, 10))
    assert any("tax-free" in a for a in feb)


def test_portfolio_fifo_tax_and_alerts(tmp_path, cfg):
    pf = Portfolio(tmp_path / "p.csv")
    pf.add("BUY", "INFY", 10, 1000, date=dt.date(2025, 1, 10), fees=20)
    pf.add("BUY", "INFY", 10, 1200, date=dt.date(2026, 3, 1))
    pf.add("SELL", "INFY", 15, 1500, date=dt.date(2026, 6, 1), fees=30)
    with pytest.raises(ValueError):
        pf.add("SELL", "INFY", 6, 1500)
    pf = Portfolio(tmp_path / "p.csv")  # reload from disk
    assert pf.open_qty("INFY") == 5
    rep = pf.tax_report(2026)
    terms = {r["term"]: r for r in rep["sales"]}
    assert terms["LTCG"]["qty"] == 10 and terms["STCG"]["qty"] == 5
    assert rep["ltcg"] == pytest.approx(10 * (1498 - 1002))
    assert rep["stcg"] == pytest.approx(5 * (1498 - 1200))
    assert rep["tax_estimate"] == pytest.approx(0.2 * rep["stcg"])  # LTCG under exemption

    pf.add("BUY", "TCS", 5, 4000, date=dt.date(2026, 12, 1), stop=3800, target=4600)
    hist = {"INFY": make_ohlcv(0.001, 3, start=1500), "TCS": make_ohlcv(0, 4, start=3000)}
    alerts = pf.alerts(hist, {"INFY": "IT", "TCS": "IT"}, cfg)
    assert any(a.startswith("STOP HIT TCS") for a in alerts)
    assert not any("Sector IT" in a or "of portfolio" in a for a in alerts)  # only 2 stocks
    cfg["risk"]["min_holdings_for_weight_alerts"] = 2
    assert any("Sector IT" in a for a in pf.alerts(hist, {"INFY": "IT", "TCS": "IT"}, cfg))


def test_backtest_trades(market, cfg):
    sectors, hist, bench = market
    res = backtest(hist, bench, cfg)
    st = res["stats"]
    tr = res["trades"]
    assert "OLD" in set(tr["symbol"]) and "BRK" not in set(tr["symbol"])  # today's can't trade yet
    old = tr[tr.symbol == "OLD"].iloc[0]
    assert old.exit_type == "target" and old.r > 2.5
    assert set(res["trades"]["exit_type"]) <= {"stop", "target", "time"}
    assert -1 <= st["max_dd"] <= 0
    later = backtest(hist, bench, cfg, start=bench.index[-5])
    assert later["stats"] == {} or later["stats"]["trades"] <= st["trades"]


def test_cli_end_to_end(tmp_path, monkeypatch, market, capsys):
    sectors, hist, bench = market
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.toml").write_text(
        "[news]\nenabled = false\n[events]\nenabled = false\n"
        "[market]\nvix = false\nfii_dii = false\n")
    monkeypatch.setattr(cli, "load_universe", lambda name: dict(sectors))
    all_hist = {**hist, "^NSEI": bench}
    monkeypatch.setattr(data, "fetch_history",
                        lambda syms, period="2y", use_cache=True:
                        {s: all_hist[s] for s in syms if s in all_hist})
    monkeypatch.setattr(data, "fetch_fundamentals", _funds(set(sectors)))
    assert cli.main(["scan"]) == 0                        # alias of `trades`
    assert "BRK" in capsys.readouterr().out
    assert (tmp_path / "reports" / "trades_log.csv").exists()
    assert cli.main(["buy", "UP1", "10", "100", "--date", "2026-01-05"]) == 0
    assert cli.main(["buy", "UP2", "5", "100", "--stop", "90", "--kind", "trade"]) == 0
    assert cli.main(["tag", "UP1", "core"]) == 0
    assert cli.main(["portfolio"]) == 0
    out = capsys.readouterr().out
    assert "UP1" in out and "core" in out and "trade" in out
    assert cli.main(["sell", "UP1", "50", "100"]) == 1  # oversell rejected
    assert cli.main(["tax"]) == 0
    assert cli.main(["daily"]) == 0
    out = capsys.readouterr().out
    i = [out.index(x) for x in ("Nifty", "SHORT-TERM", "LONG-TERM", "PAPER", "YOUR PORTFOLIO")]
    assert i == sorted(i), out
    assert (tmp_path / "reports" / "core_log.csv").exists()
    assert cli.main(["daily"]) == 0
    assert "LONG-TERM" not in capsys.readouterr().out    # core ideas only once a week
    assert cli.main(["daily", "--core"]) == 0
    assert "LONG-TERM" in capsys.readouterr().out
    assert cli.main(["track"]) == 0
    out = capsys.readouterr().out
    assert "Short-term trades" in out and "Long-term ideas" in out
