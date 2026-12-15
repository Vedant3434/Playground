# stock-bot: NSE daily screener + portfolio manager

Every trading day it scans the Nifty 100 (or any NSE index or your own watchlist),
picks **5 stocks** in healthy uptrends, and gives each one an entry price, a stop-loss,
a target, a position size, upcoming-event warnings and a news check. It also:

- keeps your portfolio, including **mutual funds and SIPs**, with P&L, **XIRR**, alerts and capital-gains tax estimates
- imports your **Zerodha tradebook**, or syncs holdings through **Kite Connect**
- **paper-trades** the picks so you can see how they would have done
- shows the **market mood**: Nifty trend, India VIX and FII/DII flows
- builds an HTML **dashboard** and runs a **backtest** with stop/target exits
- sends everything to **Telegram** each evening via GitHub Actions

> Not investment advice, and not SEBI-registered. The picks come from fixed rules.
> Paper-trade and backtest them before you put money behind them.

## Quick start

```bash
cd stock-bot
pip install -r requirements.txt
cp config.example.toml config.toml   # set your capital and risk settings

python -m nsebot scan                # today's top 5, with event warnings and news
python -m nsebot market              # Nifty trend, India VIX, FII/DII flows
python -m nsebot --help              # every command
```

## How stocks are picked

1. **Filters**: price above the 200-DMA, 50-DMA above the 200-DMA, 200-DMA rising, RSI 45–75,
   not more than 15% above the 50-DMA, and ≥ ₹10 cr average daily turnover.
2. **Score** (percentile ranks): 6-month momentum skipping the last month (30%), 3-month strength vs
   Nifty (20%), closeness to the 52-week high (20%), volume trend (10%), low volatility (10%), MACD (10%).
3. **Diversify**: at most 2 picks per sector. Optional `--fundamentals` adds PE / ROE / debt checks.
4. **Risk plan**: stop = price − 2×ATR, target = price + 4×ATR. The size is set so that hitting the stop
   costs about 1% of capital, with no position above 20%.
5. **Checks on each pick**:
   - **Events**: results or ex-dividend dates in the next 10 days, and whether the stock is in the
     NSE F&O ban list.
   - **News**: the latest Google News headlines, with red-flag words highlighted (fraud, SEBI order,
     downgrade, resignation, pledge…). If `ANTHROPIC_API_KEY` is set, Claude writes a one-line
     summary and tone for each pick.
6. **Market mood**: the Nifty trend vs its 50/200-DMA, India VIX (calm / normal / nervous / fearful),
   and the latest FII/DII cash-market flows.

## Portfolio

Trades are kept in `portfolio.csv`, which git ignores. You can open and edit it in Excel.

```bash
python -m nsebot buy INFY 20 1650 --stop 1560 --target 1850 --fees 25
python -m nsebot sell INFY 10 1800 --date 2026-12-10 --fees 20
python -m nsebot levels INFY --stop 1700
python -m nsebot portfolio        # holdings, P&L, XIRR, sector mix, alerts
python -m nsebot tax --fy 2026    # STCG / LTCG / intraday for FY2026-27
python -m nsebot track            # how past picks did
```

**Alerts**: stop-loss or target hit, trailing stop (3×ATR off the high since you bought), a holding
down 15% with no stop, a stock over 20% of the portfolio, or a sector over 40%. The 20% and 40%
limits only apply once you hold 5 or more stocks (`min_holdings_for_weight_alerts`). Funds are
left out of the stock-style alerts. Sectors come from the Nifty 500 list.

**Tax**: uses FIFO lots and a 12-month LTCG cut-off. STCG is 20% and LTCG 12.5% above ₹1.25 lakh,
for equity and equity funds. Same-day trades are shown separately, because they're taxed as
speculative income. Cess, surcharge and debt-fund rules are left out, so check with a CA.

### Zerodha

**Option 1: tradebook import (recommended).** Go to console.zerodha.com → Reports → Tradebook,
choose Equity and a date range, download the CSV, then:

```bash
python -m nsebot import-zerodha tradebook.csv
```

- Fills from the same order are merged at their average price.
- F&O trades are skipped.
- Re-importing the same file or an overlapping range never adds duplicates.
- If a sale has no matching buy, it's reported. Download a longer date range and import again.

**Option 1b: holdings statement.** Go to console.zerodha.com → Portfolio → Holdings and
download the .xlsx, then:

```bash
python -m nsebot import-zerodha holdings.xlsx
```

- Stocks and mutual funds are both imported. A fund's scheme code is looked up from its ISIN
  automatically. If that fails, find the code with `mf search` and add
  `--mf-code <ISIN>=<code>`.
- The statement has no buy dates. Shares Zerodha marks as long-term are dated a year back and the
  rest get the statement date, so the tax split is approximate and XIRR is switched off.
  Import the tradebook if you need exact dates.
- Importing a newer statement later adds only what changed. Stocks missing from the new statement
  are listed for you to record as sales, rather than sold automatically.

**Option 2: Kite Connect sync.** Create an app at developers.kite.trade, then:

```bash
export KITE_API_KEY=...  KITE_API_SECRET=...   # keep these out of git and out of chats
python -m nsebot kite login                    # open the link, log in, copy request_token
python -m nsebot kite session <request_token>  # token is valid until the next morning
python -m nsebot kite sync                     # show differences vs portfolio.csv
python -m nsebot kite sync --apply             # add adjustment trades
```

- Kite tokens expire every day, so this needs a manual login each day. Automating the login would
  bypass 2FA and break Zerodha's terms.
- The sync is read-only: it never places orders.
- Adjustment trades are dated today, so use the tradebook import when holding periods matter for tax.

### Mutual funds and SIPs

NAVs come from AMFI via api.mfapi.in. Funds are stored as `MF<scheme code>`.

```bash
python -m nsebot mf search "parag parikh flexi"           # find the scheme code
python -m nsebot mf buy 122639 50000 --date 2025-04-02     # lump sum, units at that day's NAV
python -m nsebot mf sip 122639 5000 --day 5 --from 2024-01-05   # back-fill monthly instalments
python -m nsebot mf sell 122639 120.5                      # redeem units
```

Run the `sip` command again later and it adds only the new months. Funds appear in `portfolio`,
the XIRR and `tax`.

## Paper trading

```bash
python -m nsebot paper run    # exit open positions at stop/target, then buy today's picks
python -m nsebot paper show
```

- It starts with ₹5 lakh of pretend money (`[paper]` in config).
- It charges about 0.1% per side for costs.
- A price that gaps past the stop fills at the open.
- `daily` runs paper trading automatically and records the account value in
  `reports/paper_equity.csv` for the dashboard.

## Dashboard

```bash
python -m nsebot dashboard    # writes reports/dashboard.html
```

It's a single file that works offline. It shows:

- **Tiles**: portfolio value, P&L, XIRR, paper account and hit rate of past picks
- **Charts**: allocation by sector, paper account vs Nifty, and the return of each past pick
- **Tables**: holdings and past picks

Hover over a chart for exact values. It follows your system's light or dark mode.

## Backtest

```bash
python -m nsebot backtest --years 3 --hold 20
python -m nsebot backtest --members nifty100_history.csv   # removes survivorship bias
python -m nsebot backtest --no-exits                       # hold to the end of each period
```

- Each pick exits at its stop or target, whichever is hit first. If a bar touches both, the stop is
  assumed.
- The results include trade-level win rate, average win and loss, and how each trade exited.
- Without `--members`, only today's index members are tested. That leaves out stocks that were
  dropped, so the results look better than reality.
- The `--members` file has `symbol,from,to` columns, built from NSE's index change announcements.
  Members with no Yahoo price data (usually delisted) are listed in the output.

## Daily automation (GitHub Actions + Telegram)

`.github/workflows/stock-bot-daily.yml` runs at 4:15 pm IST on weekdays. Each run does the scan,
paper trading and a portfolio review, sends a Telegram message, and builds the dashboard as a
downloadable artifact. Paper trades and the picks log are kept between runs in the Actions cache.

1. Create a Telegram bot with @BotFather. Send it a message, then get your chat id from
   `https://api.telegram.org/bot<TOKEN>/getUpdates`.
2. Add repository secrets (Settings → Secrets → Actions):
   - Required: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
   - Optional: `ANTHROPIC_API_KEY`, for Claude news summaries.
   - Optional: `PORTFOLIO_CSV`, the contents of your `portfolio.csv`, to include your holdings.
3. Scheduled runs only happen from the repository's default branch.

To run it on your own machine instead, add a cron job:
`15 16 * * 1-5 cd /path/stock-bot && python -m nsebot daily --notify`

For Claude summaries on your own machine, run `ant auth login` or set `ANTHROPIC_API_KEY`.

## Tests

```bash
pip install pytest && python -m pytest -q
```

All network calls are mocked, so the tests run offline.
