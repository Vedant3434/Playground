# stock-bot: NSE daily screener + portfolio manager

Every trading day it scans the Nifty 100 (or any NSE index or your own watchlist),
picks **5 stocks** in healthy uptrends, and gives each one an entry price, a stop-loss,
a target and a position size. It also keeps your portfolio: P&L, allocation, stop-loss
alerts, and Indian capital-gains tax estimates. It can send all of this to Telegram on a schedule.

> Not investment advice, and not SEBI-registered. The picks come from fixed rules.
> Backtest them, start with small amounts, and do your own research.

## Quick start

```bash
cd stock-bot
pip install -r requirements.txt
cp config.example.toml config.toml   # set your capital and risk settings

python -m nsebot scan                # today's top 5
python -m nsebot scan --universe nifty200 --fundamentals --top 5
python -m nsebot backtest --years 3  # how the rules did in the past
```

## How stocks are picked

1. **Filters**: price above the 200-DMA, 50-DMA above the 200-DMA, 200-DMA rising, RSI 45–75,
   not more than 15% above the 50-DMA (to avoid chasing), and ≥ ₹10 cr average daily turnover.
2. **Score** (percentile rank among stocks that pass): 6-month momentum skipping the last month (30%),
   3-month strength vs Nifty (20%), closeness to the 52-week high (20%), volume trend (10%),
   low volatility (10%), MACD (10%). You can change the weights in `config.toml`.
3. **Diversify**: at most 2 picks per sector.
4. **Optional fundamentals** (`--fundamentals`): PE ≤ 80, ROE ≥ 12%, debt/equity ≤ 1 (banks and NBFCs are exempt from the debt check).
5. **Risk plan**: stop = price − 2×ATR, target = price + 4×ATR. The size is set so that hitting the stop
   loses about 1% of your capital, and no position goes above 20% of capital.
6. **Market regime**: the report starts with the Nifty trend. In a downtrend, be careful about new buys.

## Portfolio manager

Trades are kept in a plain CSV file (`portfolio.csv`, which git ignores), so you can edit it in Excel too.

```bash
python -m nsebot buy INFY 20 1650 --stop 1560 --target 1850 --fees 25
python -m nsebot sell INFY 10 1800 --date 2026-12-10 --fees 20
python -m nsebot levels INFY --stop 1700          # move the stop up
python -m nsebot portfolio                        # holdings, P&L, sector mix, alerts
python -m nsebot tax --fy 2026                    # STCG/LTCG for FY2026-27 (FIFO lots)
python -m nsebot track                            # how past picks did (target/stopped/open)
```

Alerts include: stop-loss hit, target hit, trailing stop (3×ATR below the highest close since you bought),
a holding down 15% with no stop set, a single position over 20%, and a sector over 40%.

The tax estimate uses FIFO lots, a 12-month LTCG cut-off, STCG at 20% and LTCG at 12.5% above ₹1.25 lakh.
It leaves out cess and surcharge, so check it with your CA.

## Daily notifications (free, via GitHub Actions)

`.github/workflows/stock-bot-daily.yml` runs `python -m nsebot daily --notify` at 4:15 pm IST on weekdays.

1. Create a Telegram bot with @BotFather and copy the token. Send the bot a message, then get your chat id
   from `https://api.telegram.org/bot<TOKEN>/getUpdates`.
2. In the GitHub repo, open Settings → Secrets → Actions and add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
3. Optional: paste the contents of your `portfolio.csv` into a `PORTFOLIO_CSV` secret so the daily
   message also covers your holdings. Your trades then stay private and are never committed.

You can also run it on your own machine with cron: `15 16 * * 1-5 cd /path/stock-bot && python -m nsebot daily --notify`.

## Tests

```bash
pip install pytest && python -m pytest -q
```

The tests use synthetic price data, so they don't need the internet.

## Ideas for next features

- **News and sentiment**: pull headlines for each pick (Google News RSS or Moneycontrol) and flag bad news.
  Claude could summarise them into one line per stock.
- **Corporate events**: warn about results dates, ex-dividend dates and F&O ban lists before you buy.
- **FII/DII flows and India VIX** as extra market-regime signals.
- **Broker sync**: import holdings from Zerodha Kite or Upstox, or their tradebook CSV, instead of entering trades by hand.
  Paper-trading mode first, then order placement only with manual confirmation.
- **Mutual funds and SIPs**: track them next to stocks and show total XIRR.
- **Rebalancing assistant**: suggest trims when a position or sector goes over its limit.
- **Dashboard**: a Streamlit page with charts of holdings, equity curve and pick history.
- **Better backtest**: use historical index members (no survivorship bias), model stop-loss and target exits, and test different parameters.
- **Strategy presets**: swing (2–4 weeks), positional (3–6 months), value/quality long-term.
