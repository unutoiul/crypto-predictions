# Crypto Correlation System

A local web app and command-line tool for studying how Bitcoin's price moves spread to altcoins, and for testing whether that can be traded.

The web app is a pipeline of four steps that read each other's results: a **study** of how chosen coins respond to large Bitcoin moves, a **training** that ranks named patterns and learns the probability behind each signal, a **backtest** that builds a stop-loss and three take-profit levels for the patterns you pick, and a **live dashboard** that reads the strategy you built on the bars that have just closed. Every result is tested on months that played no part in producing it, and says plainly whether it has a tested edge.

It also implements the research engine described in `documentation/Crypto Currency Compare_ Implementation Blueprint.pdf`, which is based on Kurihara & Matsumoto (2026), *Price Transmission from Bitcoin to Altcoins: High-Frequency Evidence and Implications for Trading Strategy* (also in `documentation/`). The paper reports that small, thinly traded altcoins react to Bitcoin about a minute late, and that a simple machine-learning strategy exploiting this beats buy-and-hold by a wide margin. This project reproduces that result and then checks how much of it survives realistic trading conditions.

Everything here is research software. Nothing places orders, and nothing in it is trading advice.

## Quick start (Windows)

Requirements: Python 3.12, Node.js 18 or later, an internet connection for Binance data.

```
setup.bat      installs the Python and Node dependencies and runs the tests
start.bat      starts the backend (port 8000) and the web app (port 3000), then opens the browser
```

Or by hand, in two terminals:

```
cd backend
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python main.py                 # API on http://localhost:8000  (docs at /docs)
```

```
cd frontend
npm install
npm run dev                                 # web app on http://localhost:3000
```

## Using the web app

The app opens on **Data Download**. The numbered tabs follow the workflow from left to right, and you can jump directly to any step. Each of the steps 2 to 5 shows the chain it belongs to (study → training → strategy → live), so a signal can be traced back to the patterns and the data behind it.

| Tab | What it does |
|---|---|
| **1 Data Download** | *Download price history* fetches one-minute bars for Bitcoin and the coins you choose from the Binance public data archive (two years for a dozen coins: about 400 MB, ten minutes), and lists what is stored. You pick the coins from a table of every coin trading against USDT on Binance, ranked by its 24-hour trade count and marked high (top 10), mid (11 to 50) or low liquidity; filter by tier, sort by volume, tick to add. This is the only download steps 2 to 5 need. |
| **2 Analysis** | The study. For the coins, period and timeframes you choose (5m, 15m, 30m, 1h bars built from the one-minute bars) it finds every *impact*, a Bitcoin bar of at least a chosen number of times its usual move (any number from 1 to 10 in tenths; 2.5 to start with), and measures what each coin did in that bar and over the next 1 to 24 bars. Before the study runs, a table under the number shows what it gives on the stored Bitcoin bars for each timeframe: how large the smallest impact is, how many impacts there are and how many a day, and whether Training and Backtest will have enough of them (`/api/pipeline/impacts`). Saved studies are listed; training starts from one of them. |
| **3 Training** | Takes a saved study. Sorts every case into 16 named patterns per timeframe (the coin lags, keeps pace, overshoots or goes the other way; Bitcoin makes a new extreme, an outsized move on heavy volume, moves with or against its trend), trades each pattern on months it was not fitted to, and ranks them best first. A model per timeframe learns the probability that the coin goes on in Bitcoin's direction. Tick the patterns to carry into the backtest. |
| **4 Backtest** | Takes the ticked patterns of a training. For each one it searches 2,400 trade plans (buy or sell, stop-loss, three take-profit levels, holding time, stop moved to the entry or not, with or without the model's backing) and tests the result walk-forward on the one-minute path. One click tests each pattern on every timeframe. The result is a saved strategy. |
| **5 Live Dashboard** | Takes a saved strategy and the timeframes to watch. *Signals* shows Bitcoin against the impact threshold, and for every coin that shows one of the strategy's patterns a BUY or SELL with its probability, entry, stop and three targets as prices, followed bar by bar; a trade plan sizes the position; a board lists the chance of a rise for every coin after the last impact. *Market context* holds the backdrop gauges, the event calendar and the longer-horizon forecasts of the trade desk. Nothing places orders. |
| **Paper study** | The one-minute strategy of the paper, apart from steps 1 to 5 and with its own data. *Data* holds the research data sets (the market regimes the paper tested), the *Market Universe* screen, which ranks every coin trading against USDT by how late it follows Bitcoin and saves the candles of the coins you tick as CSV, and the list of those files. Then: lag analysis by market regime, training of the entry and hold models, the backtest with realistic fills, exit rules and controls, and the one-minute signals of a trained run. |

For your first run: in **Data Download** choose coins and *2 years* and press *Download*. In **Analysis** press *Run the study* (half a minute). In **Training** press *Start training* (a minute and a half). Tick patterns in the ranking, open **Backtest** and press *Build and test*. Then open **Live Dashboard**: the strategy you built is read every twenty seconds.

## The four steps

**How they are connected.** A study fixes the coins, the period, the timeframes and the impact threshold. A training is made from one study and carries its id; a strategy is made from one training and carries both ids; the live read-out is made from one strategy. Each is saved under `backend/reports/pipeline/` and listed in its tab, and a document cannot be deleted while something built on it exists.

**How a result is tested.** Everything is entered one minute after the bar closes, so no result assumes a price that was gone when the signal could be seen, and a round-trip cost (0.25% by default) is taken off every trade. The first 120 days only train. After that each 30-day month is scored with what was known before it began: the direction a pattern is traded in, the model, and the trade plan are all picked on earlier months only. A stop and a target touched in the same minute count as the stop. A result has a *tested edge* only if it pays at least half the cost again per trade, by three standard errors (with all trades of a day counted as one observation), in 60% of the test months, over at least 60 days.

**What the first run found** (BTC against ETH, SOL, XRP, BNB, DOGE, LINK, LTC, SUI, PEPE, TRX, NEAR, UNI, ZEC; December 2024 to November 2026; 23,045 impacts, 298,961 cases, 21 test months):

| Bars | Model skill (0.5 = coin flip) | Patterns with a tested edge | Strategies built on the best patterns, per trade after costs |
|---|---|---|---|
| 5 minutes | 0.514 | 0 of 16 | −0.20% (2,184 trades) |
| 15 minutes | 0.510 | 0 of 16 | −0.30% (3,034 trades) |
| 30 minutes | 0.496 | 0 of 16 | −0.22% (7,447 trades) |
| 1 hour | 0.520 | 0 of 16 | −0.51% (4,089 trades) |

What this says:

- **For liquid coins, what follows a Bitcoin impact is close to a coin flip.** In the impact bar itself the coins move about 1.3 times as far as Bitcoin. Afterwards the average move is a few hundredths of a percent, and the model cannot tell which coins will go on and which will turn back.
- **No pattern and no strategy passed the test.** The best pattern, buying after Bitcoin drops with its trend on 30-minute bars, made +0.18% a trade after costs in 14 of 21 months, with a reliability of 1.2 where 3 is required. Repeating the training with a 0.10% cost leaves none either (the same pattern: +0.33%, reliability 2.2).
- **A stop and three targets do not create an edge.** They change how a trade ends, not whether the signal behind it is right. Picked with hindsight, the best plans break even; picked each month from the months before, they lose about the cost.
- **The live percentages are honest about it.** The screen shows the probability as forecasts like it turned out in the test, so every signal reads between 45% and 55%, and every signal is marked “no tested edge”.
- **Where an edge was found** is the 24-hour forecast of the trade desk (below), not the minutes after an impact. The paper study shows why: small coins do follow Bitcoin late, but the move is smaller than the cost of trading it.

The settings are under `pipeline:` in `backend/config/default.yaml` (suggested coins, threshold, cost, test months, the model, the grid of stops, targets and holding times).

## The paper study: what the first full run found

All six regimes, default settings, run on 2026-11-28. Returns are for the out-of-sample week, averaged over the five small-cap coins (QKC, GNO, PIVX, CITY, BIFI).

| Regime | Thresholds found (entry / hold) | Thresholds in the paper | Buy-and-hold | Lag strategy, paper's fill assumption | Lag strategy, realistic fills |
|---|---|---|---|---|---|
| Bull (Feb–Mar 2024) | 0.0000 / −0.0001 | 0.0000 / −0.0001 | +9.4% | +120.8% | −21.7% |
| Bear (Jun–Jul 2024) | 0.0000 / −0.0001 | not reported | +6.4% | +61.5% | −35.8% |
| Sideways (Aug–Sep 2024) | 0.0000 / −0.0001 | 0.0001 / −0.0001 | +8.3% | +37.2% | −23.7% |
| Crash (Jan–Mar 2025) | 0.0001 / −0.0001 | 0.0000 / −0.0001 | −12.8% | +59.4% | −51.8% |
| Bull, appendix (Oct–Nov 2024) | 0.0000 / −0.0001 | 0.0002 / −0.0001 | +4.1% | +53.5% | −36.3% |
| Bear, appendix (Apr–May 2024) | 0.0000 / −0.0001 | 0.0001 / −0.0001 | −9.2% | +65.1% | −42.1% |

What this says:

- **The paper's statistics reproduce.** Granger F-statistics for the bull regime match the published table to the first decimal (for example Bitcoin → QKC 706.6 here, 706.5 in the paper). The hold threshold is −0.0001 in every regime, as published, and entry thresholds are at or one grid step from the published ones. Per-coin returns for the two appendix regimes, evaluated at the paper's thresholds, land close to the published tables (bear appendix: QKC +110% vs +116%, BIFI +94% vs +96%, PIVX +65% vs +69%, ETH −21% vs −17%).
- **The result is not a data-mining accident.** Deflated Sharpe Ratio 1.00 and probability of backtest overfitting 0% in every regime. Trained on random labels the strategy returns between −7% and +4%. With Bitcoin's returns shifted in time most of the edge goes (−5% to +11% in five regimes); in the bear regime +31% remains, about what the coin's own previous-minute return gives by itself.
- **Ethereum leads as well as Bitcoin does.** Using Ethereum's previous-minute return in place of Bitcoin's gives a higher out-of-sample return in all six regimes, which supports the paper's remark that Ethereum may matter as much.
- **It does not survive realistic fills.** The paper assumes each order fills at the closing price of the minute that produced the signal. For these coins that price is often stale: depending on the coin and regime, 3–16% of their minutes contain no trade at all. Filling at the first trade of the next minute and paying an estimated half-spread turns every regime negative. "Realistic" here still uses one-minute bars; whether a faster trader with order-book data could keep part of the edge is not tested.

Small differences from the paper's exact numbers are expected: the paper does not state the precise split timestamps or LightGBM settings.

## Market context: the trade desk

Open **Live Dashboard**, select *Market context* and press *Set up*. It downloads four years of hourly prices for Bitcoin, Ether and the 35 most traded coins from Binance, tests the forecasts and saves the models (about ten minutes, once). After that the page only tops up the hours that closed since.

**How a forecast is tested.** One LightGBM model per horizon is trained on every coin at once, from the last hours and days of the coin, of Bitcoin and Ether and of the whole group. It is tested walk-forward: each month is forecast by a model trained only on the data before it. The scored forecasts are sorted into 20 groups from most bearish to most bullish, and a group counts as an edge only if trading it (long if bullish, short if bearish, entering at the next hour's first price) made money after a 0.25% round-trip cost with room to spare, by three standard errors, in at least 60% of the test months. Every forecast made after training is scored again as its horizon passes: that record is the one the models could not have been tuned to.

**What the first set-up found** (33 coins, November 2022 to November 2026, 37 test months):

| Horizon | Skill (AUC, 0.5 = coin flip) | Groups with a tested edge | The most bullish 5% of forecasts |
|---|---|---|---|
| 4 hours | 0.535 | 0 of 20 | rose 57% of the time, +0.28% on average: about what the trade costs |
| 24 hours | 0.532 | 1 of 20 | rose 59% of the time, +1.31% on average, +1.06% after costs |
| 3 days | 0.536 | 0 of 20 | rose 60% of the time, +2.77% on average, but too unevenly to pass (2.8 standard errors; 3 are required) |

What this says:

- **Direction is barely forecastable.** The models rank the next move a little better than a coin flip at every horizon, and consistently so. That is not the same as an edge: for almost every forecast the move that follows is smaller than the cost of trading it.
- **One group clears the bar.** At the 24-hour horizon, forecasts with a probability of a rise above 66% (the most bullish 5%) returned 1.06% a trade after costs, with a profit in 28 of the 34 test months that had such forecasts and in 32 of the 33 coins. Over the last twelve of those months the average was +1.2%. Such forecasts are rare outside strong markets: when the desk was set up, in a falling market, no coin had one.
- **Nothing on the short side.** The most bearish forecasts were followed by falls, but not by enough, or not reliably enough, to pay for a short.
- **Read it with these caveats.** The coins are those most traded today, so coins that faded are missing and past long results are flattered. The signals cluster in strong markets: they are one bet on the market repeated across many coins, not many independent bets. Costs for small coins can exceed the 0.25% assumed.

The settings are under `desk:` in `backend/config/default.yaml` (coins, history, horizons, cost). The event dates are in `backend/config/events.yaml`; add next year's when the Fed and the Bureau of Labor Statistics publish them.

## Command line

Run from the `backend` folder with the virtual environment's Python.

```
venv\Scripts\python -m crypto_compare regimes
venv\Scripts\python -m crypto_compare download-data --all-regimes
venv\Scripts\python -m crypto_compare analyze-stats --regime bull
venv\Scripts\python -m crypto_compare train --regimes bull crash
venv\Scripts\python -m crypto_compare train --all-regimes --selection validation --features extended
venv\Scripts\python -m crypto_compare simulate --symbol QKC --regime bull --params entry=0.0 hold=-0.0001 --execution next_open_spread
venv\Scripts\python -m crypto_compare walk-forward --start 2024-02-25 --end 2024-05-01 --download
venv\Scripts\python -m crypto_compare benchmark -n 100
venv\Scripts\python -m crypto_compare runs
venv\Scripts\python -m crypto_compare report --run <run id>
```

`--help` on any command lists its options. Results are written to `backend/reports/<run id>/` (`report.html`, CSV tables, `results.json`, saved models). Reusing a `--run-id` resumes an interrupted run from its checkpoints.

## Tests

```
cd backend
venv\Scripts\python -m pytest
```

About 230 tests, a few minutes, no network needed. They run on a synthetic market in which one coin follows Bitcoin a minute late and another moves with it at once, so the correct answers are known. Among other things they check that:

- features never use the current or a later bar, and changing out-of-sample prices cannot change the thresholds selected;
- the simulator equals a direct transcription of the paper's equations on random signals;
- the Granger, VAR and impulse-response code agrees with statsmodels;
- microsecond and millisecond Binance timestamps parse to the same bars, and archive checksums are verified;
- the Deflated Sharpe Ratio rejects the best of many random strategies and accepts a real one;
- the trade desk finds a planted one-hour lag and calls it an edge, finds nothing in pure noise, and never lets an input use a bar that closes later;
- the four steps find a planted six-minute follow-through from study to live signal and call it an edge, find nothing when the coins are unrelated, never let an input see past the close of the impact bar, and resolve a stop and a target in the same minute as the stop;
- every API route works, including path-traversal attempts on run and file names.

## How the engine works

1. **Data.** One-minute klines per symbol and month from `data.binance.vision`, checked against the published SHA-256, stored as Parquet under `backend/data/binance_spot_1m/` with a manifest recording source and download time. Symbols are aligned on the bars Binance actually published; a minute a coin did not print is carried forward with zero volume and flagged.
2. **Features and labels.** For each coin, the inputs for minute *t* are Bitcoin's and the coin's log returns in minute *t−1*. Two labels: does the coin's return in minute *t* exceed the entry threshold, and does it exceed the hold threshold.
3. **Models.** Two LightGBM classifiers per coin (default settings, fixed seed).
4. **Strategy.** When flat, buy if the entry model says yes. When holding, keep holding while the hold model says yes. A fee of 0.02% is charged on every trade.
5. **Threshold search.** A 4 × 4 grid of entry and hold thresholds; the pair with the highest average in-sample return across the small caps is used for the out-of-sample week. An embargo of a few minutes separates the two periods.
6. **Checks.** Deflated Sharpe Ratio and probability of backtest overfitting across all 16 pairs; five control experiments (Bitcoin shifted in time, random labels, the coin's own return only, Bitcoin's return only, Ethereum as leader); execution scenarios (next-open fill, estimated spread, one-minute delay, order size against the minute's volume); eight exit rules (time-based, take-profit and stop-loss, ATR barriers, trailing stop, partial exits).

## Configuration

`backend/config/default.yaml` holds every setting with comments: coins, fee, threshold grid, split, model, controls, execution scenarios, exit rules, regimes. To change something, copy the keys you need into your own file and pass it with `--config` (see `config/example_config.yaml`), or set the `CC_CONFIG` environment variable to make the web API use it.

Other environment variables: `BINANCE_API_BASE`, `API_PORT` (in `backend/.env`), `CC_DATA_DIR`, `CC_REPORTS_DIR`, and `CC_DISABLE_NUMBA=1` to run the simulators without Numba.

## Project layout

```
backend/
  main.py                 FastAPI app (start here)
  settings.py             environment / .env loading
  http_client.py          shared HTTP session with retries for Binance calls
  routes/
    binance_routes.py     pairs, volumes, chart data
    market_routes.py      live liquidity ranking and the whole-market lead-lag scan
    pipeline_routes.py    the four steps: studies, trainings, strategies, live signals
    desk_routes.py        trade desk: forecasts, market backdrop, events (Live Dashboard, Market context)
    data_routes.py        CSV pair downloads, file list, simple correlations
    research_routes.py    data sets, analysis, backtests, runs, live signals (background jobs)
    training_routes.py    /api/training/* - thin layer over the research jobs
  crypto_compare/         the research engine
    data_loader.py        download, checksum, Parquet store, aligned panels
    preprocessing.py      returns, lagged features, labels, ATR, spread estimate
    stats_analysis.py     cross-correlation, ISI, Granger, VAR, impulse responses
    ml_model.py           LightGBM wrapper
    strategy.py           simulators, execution models, exit rules
    metrics.py            performance, Deflated Sharpe Ratio, PBO
    backtest.py           threshold search, out-of-sample tests, controls, walk-forward
    report.py             HTML and CSV reports
    live.py               live read-out of saved models
    market.py             live market screen: liquidity tiers, reaction of every coin to BTC and ETH
    pipeline/             the four steps: bars.py (one-minute path and the timeframes built from it), events.py
                          (impacts, inputs, patterns, outcomes), analysis.py (study), training.py (pattern ranking
                          and the model), builder.py (stop and three targets, walk-forward), live.py, store.py
    desk/                 trade desk: feeds.py (public data sources), bars.py (hourly store), forecast.py
                          (direction models and their walk-forward test), backdrop.py, events.py
    jobs.py, runs.py      background jobs and stored runs for the API
    cli.py                command line
  config/                 default.yaml, example_config.yaml, events.yaml (dates of scheduled releases)
  tests/                  pytest suite
  data/                   downloads (not in git)
  reports/                runs and reports (not in git)
frontend/
  src/App.jsx             tabs and connection indicator
  src/pages/              one file per tab: DataDownload, Study (Analysis), Patterns (Training), Strategies (Backtest),
                          LiveDashboard, PaperStudy (which hosts LagAnalysis, Training and Backtest of the paper)
  src/components/         common/ (shared building blocks), pipeline/ (the four steps), desk/, data/, paper/,
                          dashboard/, analysis/, training/, backtest/ (the paper study)
  src/theme/              colors.js, theme.js (MUI), charts.js (Highcharts), heat.js, typography.js
  src/services/api.js     the only API client
  src/hooks/, src/utils/  background-job polling, the saved studies, trainings and strategies shared by the four
                          steps, the paper's saved runs; formatting, labels
  scripts/check-colors.mjs  enforces the colour rule below
documentation/            the blueprint and the paper
```

## Theme and colours

`frontend/src/theme/colors.js` is the only place a colour is written. Change a value there and the interface, the charts and the heat tables follow.

- In components, use theme names (`color: 'text.secondary'`, `bgcolor: 'success.main'`) or `useTheme()` for hand-drawn SVG.
- For charts, use `theme/charts.js` (shared style and chart builders) and `theme/heat.js` (heat-table scales).
- Only files in `src/theme/` import `colors.js`. Run `npm run check:colors` in `frontend` to verify both rules.

The HTML report is generated by the backend and has its own colours in `backend/crypto_compare/report.py`. The embedded TradingView chart follows the theme's light/dark mode and background; its candle colours are TradingView's own.

## Known limits

- Realistic execution is modelled from one-minute bars (next-bar open, a spread estimated from return autocorrelation, volume-based order limits). Tick-level or order-book simulation is not implemented.
- The liquidity test in Lag Analysis uses only the downloaded coins; the paper ran it across all ~370 Binance pairs. The Market Universe card in Data Download does run it across every coin, but only on the latest ~1,000 one-minute bars (about 17 hours), where a correlation below roughly 0.09 is noise.
- Market Universe leaves out pegged assets by name (`PEGGED_ASSETS` in `backend/crypto_compare/market.py`) and tokenised stocks and ETFs by Binance's trading group (`TOKENISED_GROUP` in `backend/routes/market_routes.py`, as observed in November 2026). If Binance renumbers that group, stock tokens such as TSLAB reappear in the low-liquidity tier until the constant is updated.
- The trade desk reads free public sources (Binance, alternative.me, DefiLlama, CoinGecko, Yahoo Finance, ForexFactory). A source that does not answer is named on the page and left out of the score; the Yahoo Finance endpoint is unofficial and can change without notice.
- The desk's forecasts are fixed when an hour closes and are tested with an entry at the next hour's first price. Acting later in the hour, or on a coin whose spread is wider than assumed, is outside what was tested.
- The market backdrop uses fixed rules of thumb, not fitted thresholds. The page shows what followed each backdrop in the stored history; with weekly outcomes that is under two hundred independent observations.
- BIFI/USDT and PIVX/USDT no longer trade on Binance, so the Live Dashboard leaves them out (`DELISTED` in `backend/crypto_compare/live.py`). Any other coin with no recent bars on Binance is also left out of the Live Dashboard until its bars come back. Research runs still include them, using their historical data from the archive.
- Background jobs live in the server's memory: restarting the backend forgets running jobs (finished runs stay on disk, and an interrupted run can be resumed by run id from the command line).
- The four steps test on the coins you choose. Coins chosen because they are large today were not all large two years ago, which flatters past results; none passed anyway.
- In the backtest a signal is entered one minute after its bar closes and the path is read from one-minute bars. The live read-out follows a trade on bars of its own timeframe, so a stop and a target inside one bar count as the stop: live outcomes of short trades read a little worse than the backtest would score them.
- A SELL needs a futures or margin account, where fees and funding differ from the spot cost assumed. On a spot account read it as: do not hold this coin now.
- Signals of one impact are one bet on the market repeated across the coins, not independent bets. The reliability figure allows for that; a position size per signal does not.
## Troubleshooting

- **"Disconnected" in the top-right corner**: the backend is not running. Start it with `venv\Scripts\python main.py` in `backend`.
- **Port already in use**: change `API_PORT` in `backend/.env` and `VITE_API_URL` in `frontend/.env`; the web app's port is in `frontend/vite.config.js`.
- **"no stored data for …"**: download the regime first (Data Download tab, or `download-data` on the command line).
- **"no stored one-minute bars for …"** in Analysis: press *Download* beside the message, or use *Bars for the four steps* in the Data Download tab.
- **Binance errors**: requests are retried automatically; a persistent failure usually means the network blocks `api.binance.com` or `data.binance.vision`.

## Disclaimer

Backtest results are hypothetical. They leave out real-world frictions, past patterns may not persist, and cryptocurrency trading carries substantial risk. Use this project to learn and to test ideas, not as a basis for investing.
