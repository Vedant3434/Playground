# stock-bot: NSE long-term ideas, selective trades and a portfolio manager

Built for **long-term investing first**, with short-term trades only when a setup is unusually strong.
After each trading day it sends one message:

1. **Market mood**: the Nifty trend, India VIX and FII/DII flows
2. **Short-term trades**: 0–2 strict breakout setups, and only when the market allows. Most days there are none.
3. **Long-term ideas** (weekly, on the first run from Monday): up to 5 quality businesses in sound uptrends,
   each with a **buy zone** instead of a tight stop
4. **Your portfolio**: long-term checks on core holdings, and stop/target alerts on trades

It also:

- keeps your portfolio, including **mutual funds and SIPs**, with P&L, **XIRR** and capital-gains tax estimates
- tags each holding **core** (long-term) or **trade** (short-term) and watches each kind differently
- imports your **Zerodha tradebook or holdings statement**, or syncs holdings through **Kite Connect**
- **paper-trades** the short-term trades so you can see whether they're worth taking
- builds an HTML **dashboard** and **backtests** the trade rules
- sends everything to **Telegram** each evening via GitHub Actions

> Not investment advice, and not SEBI-registered. The ideas come from fixed rules.
> Do your own research, and paper-trade the short-term rules before you put money behind them.

## Quick start

```bash
cd stock-bot
pip install -r requirements.txt
cp config.example.toml config.toml   # set your capital and risk settings

python -m nsebot core                # this week's long-term ideas
python -m nsebot trades              # today's breakout trades (often none)
python -m nsebot market              # Nifty trend, India VIX, FII/DII flows
python -m nsebot daily               # everything above, plus your portfolio
python -m nsebot --help              # every command
```

## Long-term ideas (`core`, weekly)

The default universe is the Nifty 500.

1. **Price shortlist**: at least ₹5 cr average daily turnover, no more than 10% below the 200-DMA, and a
   200-DMA that isn't falling. The best 100 by 12-month momentum go on to the fundamentals check.
2. **Quality gate** (Yahoo fundamentals): ROE ≥ 15%, debt/equity ≤ 0.5 (banks and NBFCs exempt),
   PE between 0 and 60, and earnings and revenue not shrinking. Stocks with no fundamentals data are skipped.
3. **Score** (percentile ranks): quality 35% (ROE, margins), growth 25% (earnings, revenue),
   value 20% (earnings yield) and momentum 20% (12-month trend). At most 2 ideas per sector.
4. **Buy zone**: from the nearest support (the 50-DMA, or the 200-DMA when the price is under the 50-DMA)
   up to 2% above today's price. Accumulate in parts rather than chasing.
   A stock stretched more than 25% above its 200-DMA gets a warning.

5. **Sanity checks**: growth above +100% counts as +100% in the score and is marked "low base"
   (a jump from a tiny year-ago profit). A PE below 8 earns no extra value credit. A low PE in a
   cyclical business (oil and gas, metals, chemicals, shipping…), or straight after an earnings jump,
   gets a warning that profits may be at a peak.

It runs once a week because fundamentals change slowly. Set `[core] weekday` to change the day,
or run `daily --core` (or tick "core" when running the workflow by hand) to get them again.

## Short-term trades (`trades`, daily)

A trade needs **all** of these on the same day:

- a close at a new **52-week high**, out of a quiet 30-day base (range ≤ 15%)
- volume at least **2× the 50-day average**
- the **top 10%** of the universe for 3-month strength against the Nifty
- price above the 50-DMA, which is above the 200-DMA; turnover ≥ ₹10 cr; daily range (ATR) ≤ 4% of price
- the **market** is in an uptrend (Nifty above its 50- and 200-DMA) and India VIX is 18 or lower

Each trade comes with a stop 1.5×ATR below entry and a target 3× that risk above it (3:1).
The size is set so that hitting the stop costs about 1% of capital, with no position above 20%.
At most 2 a day. When the market filter is off, the message says why.

Both kinds of idea get **event warnings** (results or ex-dividend in the next 10 days, the F&O ban list)
and a **news check** (Google News headlines with red-flag words such as fraud, SEBI order or pledge).
Headlines that don't mention the company's name or symbol are dropped.
If `ANTHROPIC_API_KEY` is set, Claude writes a one-line summary.

## Portfolio

Trades are kept in `portfolio.csv`, which git ignores. You can open and edit it in Excel.

```bash
python -m nsebot buy INFY 20 1650 --fees 25                          # a core (long-term) holding
python -m nsebot buy TATAPOWER 50 420 --kind trade --stop 400 --target 480
python -m nsebot tag INFY trade   # or: tag INFY core
python -m nsebot sell INFY 10 1800 --date 2026-12-10 --fees 20
python -m nsebot levels INFY --stop 1700
python -m nsebot portfolio        # holdings, P&L, XIRR, sector mix, alerts
python -m nsebot tax --fy 2026    # STCG / LTCG / intraday for FY2026-27
python -m nsebot track            # how past trades and long-term ideas did
```

Holdings are **core** unless you tag them `trade`. Older files with no `kind` column count as core.

**Alerts on core holdings** (no trailing stops; a long-term holding is meant to ride out dips):
- **REVIEW** when it has stayed below its 200-DMA for about 3 months, or is 30% or more below its 52-week high
- **QUALITY** when, in the weekly fundamentals check, ROE drops below 10%, debt/equity rises above 1.5
  (non-financials), or earnings fall 20% or more
- **TAX**: a countdown when a profitable lot is within 30 days of turning long-term. In February and March,
  how much long-term gain you can still book tax-free under the ₹1.25 lakh yearly exemption

**Alerts on trades**: stop-loss or target hit, a trailing stop (3×ATR off the high since you bought),
and a trade down 15% with no stop.

**For both**: a stock over 20% of the portfolio or a sector over 40%. These limits only apply once you
hold 5 or more stocks (`min_holdings_for_weight_alerts`). Funds are left out of the stock-style alerts.
Sectors come from the Nifty 500 list.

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
python -m nsebot paper run    # exit open positions at stop/target, then take today's trades
python -m nsebot paper show
```

Only the short-term trades are paper-traded. Long-term ideas aren't, because they're meant to be held for years.

- It starts with ₹5 lakh of pretend money (`[paper]` in config).
- It charges about 0.1% per side for costs.
- A price that gaps past the stop fills at the open.
- `daily` runs paper trading automatically and records the account value in
  `reports/paper_trades_equity.csv` for the dashboard.

## Dashboard

```bash
python -m nsebot dashboard    # writes reports/dashboard.html
```

It's a single file that works offline. It shows:

- **Tiles**: portfolio value, P&L, XIRR, paper account and hit rate of past trades
- **Charts**: allocation by sector, paper account vs Nifty, and the return of each past trade and long-term idea
- **Tables**: holdings (with their core/trade tag) and past ideas

Hover over a chart for exact values. It follows your system's light or dark mode.

## Backtest

```bash
python -m nsebot backtest --years 5
python -m nsebot backtest --members nifty500_history.csv   # removes survivorship bias
```

- It replays the **short-term trade rules** day by day, market filter included, and takes at most 2 new
  trades a day and 5 open at once.
- Each trade exits at its stop, its target or after 40 trading days. If a bar touches both, the stop is
  assumed. Costs of about 0.25% a round trip are charged.
- It reports trades per year, win rate, average result in R (multiples of the risk taken), exit types,
  and an account curve risking 1% per trade against the Nifty.
- The long-term screen isn't backtested, because that would need years of point-in-time fundamentals.
- Without `--members`, only today's index members are tested. That leaves out stocks that were
  dropped, so the results look better than reality. The `--members` file has `symbol,from,to` columns.
  Members with no Yahoo price data (usually delisted) are listed in the output.

## Daily automation (GitHub Actions + Telegram)

`.github/workflows/stock-bot-daily.yml` runs at 4:15 pm IST on weekdays. Each run checks for trades,
adds the long-term ideas on the first run of the week, paper-trades the trades, reviews your
portfolio and sends a Telegram message. Paper
trades and the trade and idea logs are kept between runs in the Actions cache.

1. Create a Telegram bot with @BotFather. Send it a message, then get your chat id from
   `https://api.telegram.org/bot<TOKEN>/getUpdates`.
2. Add repository secrets (Settings → Secrets → Actions):
   - Required: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
   - Optional: `ANTHROPIC_API_KEY`, for Claude news summaries.
   - Optional: `PORTFOLIO_CSV`, the contents of your `portfolio.csv`, to include your holdings.
     After a `tag` or a new buy, paste the updated file into the secret again.
3. Scheduled runs only happen from the repository's default branch.

### Ask the bot on Telegram

`.github/workflows/stock-bot-telegram.yml` checks for messages you've sent the bot every 15 minutes
and replies (GitHub can't keep a listener running, and its schedules often run late, so expect
15–30 minutes). It only answers your `TELEGRAM_CHAT_ID`, and only reports data.

| Send | Reply |
|---|---|
| `/stock TDPOWERSYS` (or just `TDPOWERSYS`) | price and trend, 52-week high, PE / ROE / debt / growth, the long-term quality check, today's breakout check, events, headlines, and your holding with its alerts |
| `/portfolio` | holdings, P&L and alerts |
| `/market` | Nifty trend, India VIX, FII/DII flows |
| `/ideas` | this week's long-term ideas and how they've moved since |
| `/trades` | the latest short-term trades |
| `/dashboard` | the dashboard as an HTML file |
| `/help` | the list |

Run it by hand with `python -m nsebot bot`.

**Privacy**: this repository is public, so its Actions logs are too. The workflows never print
your report or the bot's replies to the log (`daily --quiet`), and the dashboard is sent to
Telegram rather than uploaded as a public artifact.

To run it on your own machine instead, add a cron job:
`15 16 * * 1-5 cd /path/stock-bot && python -m nsebot daily --notify`

For Claude summaries on your own machine, run `ant auth login` or set `ANTHROPIC_API_KEY`.

## Tests

```bash
pip install pytest && python -m pytest -q
```

All network calls are mocked, so the tests run offline.
