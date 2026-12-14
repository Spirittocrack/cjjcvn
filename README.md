> 📊 **free trading signals — daily picks** · [daily picks](https://194-242-56-10.sslip.io/m/gh)

# India Trader dashboard

A local dashboard for Indian stocks (NSE **and** BSE) and mutual funds, covering both long-term investing and day trading. It runs on your own computer at http://127.0.0.1:8766 and uses only the Python standard library, so there is nothing to install. Every number on screen links to the page it came from, so you can check it there.

> Education and tooling, not investment advice. Not SEBI-registered research.

## Start

- **Mac:** double-click `Start (Mac).command`.
- **Windows:** double-click `Start (Windows).bat`.
- **Terminal:** `python3 app/server.py` (add `--no-browser` and/or `--port 8766`).

Requires Python 3.9+. Two optional extras:
- Node/npx for the Kite connection.
- The `claude` CLI for the Bull vs Bear debate.

## Pages

| Page | What it does |
|---|---|
| Market Today | Shows Nifty / Next 50 / Midcap / Smallcap / Bank / VIX plus **Sensex, Bankex, BSE Midcap/Smallcap/500/IT**; market breadth (advances vs declines) and index P/E, P/B, dividend yield; global cues (S&P 500, Nasdaq, Nikkei, Hang Seng, USD/INR, Brent, gold, US 10-year); sectors; FII vs DII; this week's board meetings; top movers; and ET Markets news |
| My Portfolio | Your holdings with a signal for each stock: Add on dips / Hold / Book partial profit / Trim (too big) / Review. Each signal lists its reasons. Kite holdings can be viewed or imported |
| Watchlist | NSE or BSE stocks used by News, Day Trade and quick picks |
| All Stocks | A live list of every NSE and BSE stock (about 5,000+ companies): listed on both, NSE only, or BSE only, with live prices |
| Ideas by Size | Ranks NIFTY 100 (large), MIDCAP 150 (mid) and SMALLCAP 250 (small) using a transparent rule checklist. Click a stock to see the evidence |
| Stock Analysis | Search by name, NSE/BSE symbol, BSE code or ISIN. "At a glance" checks (valuation, quality, growth, financial health, trend). P/E (vs sector and its own 5-year median, with a 5-year P/E chart), EPS, P/B, PEG, earnings yield, ROCE/ROE, debt/equity, interest cover, free cash flow, cash conversion, Piotroski-style quality checks; RSI, MACD, Bollinger %B, beta, volatility; ten years of results; peer comparison; quarterly results; promoter/FII/DII holding; deals; dividends/splits/bonuses; NSE filings and news |
| Bull vs Bear | Claude argues both sides using only the facts the dashboard fetched. Every point cites a link |
| Mutual Funds | AMFI NAV history (via mfapi.in): returns, CAGR, worst fall, Direct vs Regular. Track your own funds |
| Time Machine | Type a stock: "₹1 lakh invested N years ago is worth ₹X today", on an interactive chart of your money vs the same amount in the Nifty 50 and the Sensex (real daily prices back to listing, up to 20 years, dividends and splits included). Optional monthly SIP with XIRR. Returns for 1M–Max with CAGR, every calendar year vs the Nifty, worst fall and recovery, how often each holding period (1 month–5 years) made money and beat the Nifty, the whole-life price chart, and the range of outcomes for the next period. Works for BSE-only stocks. Also a day-trade replay on 5-minute bars |
| Big Players | Whole market: FII/DII today, bulk and block deals. For one stock: whether promoters, FIIs, DIIs and retail bought or sold this quarter (in plain words), plus that stock's own bulk and block deals |
| IPOs | Open and upcoming issues with subscription, and how recent mainboard listings have performed against their issue price |
| News | Google News (India) and NSE filings for your watchlist and holdings, tagged (results, dividend, deal, rating...) |
| Day Trade | Opening-range breakout scan → plan (stop / target) → size including Zerodha charges → risk check → a ticket to enter in Kite yourself |
| Settings | Limits, portfolio lock, Kite check |

## Background jobs

Slow pages (portfolio signals, ranking ideas, stock analysis, Time Machine, Bull vs Bear, news, breakout scan, fund analysis) run as background jobs on the dashboard's server. Switch to another page while one runs: it keeps going, shows under "Running in background" in the sidebar, and pops a notice when it is ready. Come back to the page and the result is there. Asking for the same thing twice joins the job already running instead of starting another.

## NSE and BSE

The dashboard loads the full list of listed shares on both exchanges every morning from Zerodha Kite's public instrument files (`api.kite.trade/instruments/NSE` and `/BSE`, no login), matched with NSE's own equity lists. Each stock knows where it trades:
- on both: NSE is used for prices, and the BSE code is shown and linked;
- NSE only (or BSE only): that exchange is used everywhere: quotes, history, Time Machine, day-trade ticket.

Type `BSE:SYMBOL`, `SYMBOL.BO` or a 6-digit BSE code to force the BSE listing. BSE's own website API blocks automated clients, so BSE prices come from Kite (live) or Yahoo (`.BO`, delayed).

## Data sources (fallbacks in order)

- **Stock list (NSE + BSE):** Kite public instrument dumps + NSE EQUITY_L / SME lists (daily).
- **Quotes:** Kite MCP (read-only, one batched call for every stock, NSE and BSE) → NSE website → Yahoo Finance (`.NS` / `.BO`).
- **BSE indices:** Kite MCP → Yahoo (Sensex).
- **Daily prices:** Yahoo (`SYMBOL.NS`, or `.BO` for BSE) → Screener.in price chart. Long history for the Time Machine: Yahoo back to listing, up to 20 years, adjusted for dividends and splits.
- **Global cues:** Yahoo Finance.
- **Intraday 5-minute bars:** Yahoo (about 15 minutes delayed).
- **Fundamentals:** Screener.in (consolidated, falling back to standalone): ratios, ten-year P&L, balance sheet, cash flow, peers, P/E history.
- **FII/DII, deals, IPOs, filings, corporate actions, board meetings, holidays, indices, breadth:** nseindia.com JSON APIs.
- **Cap buckets:** niftyindices.com constituent CSVs.
- **Mutual funds:** mfapi.in (AMFI NAVs).
- **News:** Google News RSS (en-IN), Economic Times Markets RSS.

Renamed symbols are followed automatically using NSE's symbol-change list (for example TATAMOTORS → TMPV). Stocks that Screener files under a BSE code, or that Yahoo only has on BSE (for example NSDL), are found automatically too.

## Safety

- **No orders, ever.** The code has no order, GTT, alert or logout calls. `core/kite.py` has an allow-list:
  - holdings, positions, margins and profile
  - quote, ltp, ohlc and search
  - MF holdings and session status

  Anything else raises `KiteBlocked`. Tests check this.
- **Portfolio locked by default.** While "Allow portfolio edits" is off in Settings, nothing can overwrite your saved holdings or fund list. That includes importing from Kite. Every change is written to `trader/state/audit.log`.
- The server listens on 127.0.0.1 only. It checks the Host header and requires an `X-Dashboard` header on API calls.

## Kite connection

The dashboard runs `npx -y mcp-remote https://mcp.kite.trade/mcp`, which reuses the Kite login you already made in Claude Desktop (stored in `~/.mcp-auth` on your computer, never in this folder). If the session has expired, log in again from Claude Desktop.

How it is used efficiently:
- one long-lived connection, started in the background when the dashboard starts;
- every quote request is a single batched call (up to 500 instruments, NSE and BSE mixed), cached for 15 seconds;
- a single reader thread matches each reply to its request, so a slow call can't mix up answers;
- after a failure Kite is skipped for 5 minutes (Settings → "Check Kite connection" retries at once), so pages never wait on a dead session;
- Kite's public instrument files supply the full NSE + BSE stock list.

## Limits

- Kite historical candles: "Insufficient permission" on this login, so price history comes from Yahoo or Screener.
- Coin MF holdings through Kite came back empty. Add your funds on the Mutual Funds page.
- Tickertape, INDmoney, Paytm Money, Univest and Powerup have no public personal-data API. The dashboard links to them instead.
- NSE data can lag, and some NSE endpoints occasionally block automated clients; the fallbacks above cover quotes and prices.
- Scores are mechanical checklists, not predictions.

## Tests

Offline (no network, about a second):

```
python3 -I tests/test_offline.py
```

There are 43 offline tests. They run against real saved responses in `tests/fixtures` and cover:
- parsers, including the NSE + BSE instrument lists and the BSE-only / both-exchange merge
- analytics: ratios (PEG, interest cover, cash conversion, quality checks), MACD, beta, Time Machine maths (drawdown, holding odds, outcome bands, XIRR), sizing with charges, ORB, risk check
- background jobs (run, progress, joining a duplicate, writes never allowed as jobs)
- safety rules: Kite guard, batched and cached Kite reads, portfolio lock, symbol validation, NSE clock, no secrets or personal paths in the repo

End to end (real browser, live data, about 2 minutes):

```
cd tests && npm install --no-save playwright-core && node e2e.mjs
```

It starts its own copy of the dashboard on port 8796 with a throw-away data folder and Kite switched off. It then clicks through Market Today, All Stocks, the search box, Stock Analysis (a BSE-only and an NSE stock), Time Machine (including leaving the page while it runs), Portfolio, Ideas, Watchlist and Day Trade. It also checks phone width for horizontal scroll and fails on any JavaScript error. It uses your installed Google Chrome; set `CHROME=/path/to/chrome` elsewhere.

## Publishing this repo

Nothing personal is committed:
- `trader/` (your holdings, watchlist, limits, trade log, audit log, caches) is git-ignored.
- The Kite login lives in `~/.mcp-auth`, outside the repo.
- There are no API keys; every data source is public.

A test fails if a key-like string or a personal home-folder path appears in the code, docs or fixtures. To keep your data elsewhere, set `TRADER_DATA_DIR`.

Your data lives in `trader/`, which git ignores.

## Contributing

Improved it? Please open a pull request or link your fork. Contributions are welcome.

## License

[MIT](LICENSE) © 2026 Chahat Agarwal. You are free to use, change and share this code, including commercially, as long as the copyright notice is kept.

The license covers this code only, not the market data it fetches. NSE, BSE, Screener.in, Yahoo Finance, AMFI/mfapi.in, niftyindices.com, Google News and Zerodha Kite each have their own terms of use; you are responsible for following them. Education and tooling, not investment advice.


---

### 📡 Daily signals

- free trading signals — daily picks → https://194-242-56-10.sslip.io/m/gh
- [Get the picks →](https://194-242-56-10.sslip.io/m/gh)
