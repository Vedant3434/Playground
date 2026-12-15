import datetime as dt

import numpy as np
import pandas as pd
import pytest

from nsebot import cli, data
from nsebot import indicators as ind
from nsebot.backtest import backtest
from nsebot.config import load_config
from nsebot.portfolio import Portfolio
from nsebot.screener import compute_features, market_regime, run_scan

DAYS = 600


def make_ohlcv(drift: float, seed: int, vol: float = 0.012, start=100.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-12-14", periods=DAYS)
    close = start * np.exp(np.cumsum(drift + vol * rng.standard_normal(DAYS)))
    high = close * (1 + np.abs(rng.normal(0, 0.006, DAYS)))
    low = close * (1 - np.abs(rng.normal(0, 0.006, DAYS)))
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close,
                         "Volume": rng.integers(2_000_000, 4_000_000, DAYS)}, index=idx)


@pytest.fixture
def market():
    sectors = {f"UP{i}": ("IT" if i < 4 else f"S{i}") for i in range(8)}
    sectors.update({f"DOWN{i}": "Metals" for i in range(4)})
    hist = {s: make_ohlcv(0.0012 + 0.0001 * i, seed=i) for i, s in enumerate(sectors) if s.startswith("UP")}
    hist.update({s: make_ohlcv(-0.001, seed=100 + i) for i, s in enumerate(sectors) if s.startswith("DOWN")})
    bench = make_ohlcv(0.0004, seed=999, vol=0.008, start=20000)
    return sectors, hist, bench


@pytest.fixture
def cfg():
    c = load_config("does-not-exist.toml")
    c["scan"]["rsi_max"] = 100  # synthetic uptrends run hot
    c["scan"]["max_ext_above_50dma"] = 1.0
    return c


def test_indicators_ranges():
    df = make_ohlcv(0.001, 1)
    r = ind.rsi(df["Close"]).dropna()
    assert r.between(0, 100).all()
    assert (ind.atr(df).dropna() > 0).all()


def test_features_need_history():
    assert compute_features(make_ohlcv(0.001, 1).iloc[:100], None) is None


def test_scan_picks_uptrends_and_caps_sector(market, cfg):
    sectors, hist, bench = market
    picks, table = run_scan(hist, sectors, bench["Close"], cfg)
    assert len(picks) == 5
    assert all(p.symbol.startswith("UP") for p in picks)
    assert not any(s.startswith("DOWN") for s in table.index)
    assert sum(p.sector == "IT" for p in picks) <= cfg["scan"]["max_per_sector"]
    for p in picks:
        assert p.stop < p.close < p.target and p.qty > 0
        # loss at stop stays within risk budget
        assert p.qty * (p.close - p.stop) <= cfg["risk"]["capital"] * cfg["risk"]["risk_per_trade"] + 1


def test_fundamental_filter(market, cfg):
    sectors, hist, bench = market
    cfg["scan"]["fundamentals"] = True
    bad = {s: {"pe": 200, "roe": 0.2, "de": 10} for s in hist}
    picks, _ = run_scan(hist, sectors, bench["Close"], cfg, fundamentals_fn=lambda syms: bad)
    assert picks == []


def test_regime(market):
    assert "Nifty" in market_regime(market[2]["Close"])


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


def test_backtest_runs(market, cfg):
    sectors, hist, bench = market
    res = backtest(hist, sectors, bench, cfg, hold_days=40)
    assert len(res["periods"]) > 3
    assert res["strategy"]["total"] > res["nifty"]["total"]  # uptrend stocks vs flat-ish index


def test_cli_end_to_end(tmp_path, monkeypatch, market, capsys):
    sectors, hist, bench = market
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.toml").write_text(
        "[scan]\nrsi_max = 100\nmax_ext_above_50dma = 1.0\n"
        "[news]\nenabled = false\n[events]\nenabled = false\n"
        "[market]\nvix = false\nfii_dii = false\n")
    monkeypatch.setattr(cli, "load_universe", lambda name: dict(sectors))
    all_hist = {**hist, "^NSEI": bench}
    monkeypatch.setattr(data, "fetch_history",
                        lambda syms, period="2y", use_cache=True:
                        {s: all_hist[s] for s in syms if s in all_hist})
    assert cli.main(["scan"]) == 0
    assert "1. UP" in capsys.readouterr().out
    assert (tmp_path / "reports" / "picks_log.csv").exists()
    assert cli.main(["buy", "UP1", "10", "100", "--date", "2026-01-05", "--stop", "90"]) == 0
    assert cli.main(["portfolio"]) == 0
    assert "UP1" in capsys.readouterr().out
    assert cli.main(["sell", "UP1", "50", "100"]) == 1  # oversell rejected
    assert cli.main(["tax"]) == 0
    assert cli.main(["track"]) == 0
    assert cli.main(["daily"]) == 0
    assert "YOUR PORTFOLIO" in capsys.readouterr().out
