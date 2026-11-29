# Crypto Correlation System

A local web app and command-line tool for studying how Bitcoin's price moves spread to altcoins, and for testing whether that can be traded.

It implements the research engine described in `documentation/Crypto Currency Compare_ Implementation Blueprint.pdf`, which is based on Kurihara & Matsumoto (2026), *Price Transmission from Bitcoin to Altcoins: High-Frequency Evidence and Implications for Trading Strategy* (also in `documentation/`). The paper reports that small, thinly traded altcoins react to Bitcoin about a minute late, and that a simple machine-learning strategy exploiting this beats buy-and-hold by a wide margin. This project reproduces that result and then checks how much of it survives realistic trading conditions.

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

The app opens on **Data Download**. The numbered tabs follow the workflow from left to right, and you can jump directly to any step.

| Tab | What it does |
|---|---|
| **Data Download** | *Research Data Sets* fetches one-minute bars for the six market regimes of the paper from the Binance public data archive (about 90 MB, a couple of minutes). Below it, *Market Universe* ranks every coin trading against USDT by 24-hour trade count (the paper's liquidity measure), measures how each one lines up with BTC and ETH over the latest ~1,000 minutes (same minute, one minute later), and saves the candles of the coins you tick as CSV. |
| **Lag Analysis** | For a regime: cross-correlation of each coin with Bitcoin at lags of −5 to +5 minutes, Granger causality tests in both directions, and each coin's response to a Bitcoin shock. Shows which coins react at once and which react late. |
| **Training** | Starts a run: trains the entry and hold models on the first weeks of a regime (or fold by fold over a date range), picks the thresholds, and tests the frozen strategy on the final week. Then shows what the models learned: how well they rank minutes (AUC), how often their picks come true, how well calibrated and how confident they are, how much they lean on Bitcoin, how they score with an input removed, and whether the result carries over from the training period to the test week. |
| **Backtest** | What trading on a run's models would have returned over the test week: every regime side by side, the portfolio under the paper's assumptions and under realistic fills, each coin, the threshold search with its overfitting checks, the execution scenarios, alternative exit rules and the control experiments. Each run also has a standalone HTML report and CSV files. |
| **Live Dashboard** | The trade desk: three checks before a trade. *Direction forecasts* give, for BTC, ETH and the most traded coins, the probability that the price is higher in 4 hours, 24 hours and 3 days, the size of move to expect, and whether forecasts that confident paid after costs when tested on months the model had not seen. *Market backdrop* scores eleven gauges (Bitcoin trend, breadth, funding, Fear & Greed, stablecoin supply, the dollar, stocks, yields, VIX) and shows what followed each kind of backdrop before. *Event risk* lists the Fed decisions, inflation and jobs reports and options expiries ahead with how far prices moved around past ones. A trade planner sizes a position from the loss you accept. Below, the one-minute signals of a trained run. Nothing places orders. |

For your first run, download a market period under **Research Data Sets**. Use **Lag Analysis** if you want to see which coins followed Bitcoin. In **Training**, select that period under *Market regimes* and press *Start*. When the run finishes, **Training** shows what the models learned and **Backtest** what trading on them would have returned; open **Live Dashboard** to read the saved model’s signals.

## What the first full run found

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

## The trade desk

Open **Live Dashboard** and press *Set up*. It downloads four years of hourly prices for Bitcoin, Ether and the 35 most traded coins from Binance, tests the forecasts and saves the models (about ten minutes, once). After that the page only tops up the hours that closed since.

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

About 200 tests, a few minutes, no network needed. They run on a synthetic market in which one coin follows Bitcoin a minute late and another moves with it at once, so the correct answers are known. Among other things they check that:

- features never use the current or a later bar, and changing out-of-sample prices cannot change the thresholds selected;
- the simulator equals a direct transcription of the paper's equations on random signals;
- the Granger, VAR and impulse-response code agrees with statsmodels;
- microsecond and millisecond Binance timestamps parse to the same bars, and archive checksums are verified;
- the Deflated Sharpe Ratio rejects the best of many random strategies and accepts a real one;
- the trade desk finds a planted one-hour lag and calls it an edge, finds nothing in pure noise, and never lets an input use a bar that closes later;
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
    desk_routes.py        trade desk: forecasts, market backdrop, events (Live Dashboard)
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
  src/pages/              one file per tab: DataDownload, LagAnalysis, Training, Backtest, LiveDashboard
  src/components/         common/ (shared building blocks), dashboard/, desk/, data/, analysis/, training/, backtest/
  src/theme/              colors.js, theme.js (MUI), charts.js (Highcharts), heat.js, typography.js
  src/services/api.js     the only API client
  src/hooks/, src/utils/  background-job polling, the saved runs shared by Training and Backtest; formatting, labels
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
## Troubleshooting

- **"Disconnected" in the top-right corner**: the backend is not running. Start it with `venv\Scripts\python main.py` in `backend`.
- **Port already in use**: change `API_PORT` in `backend/.env` and `VITE_API_URL` in `frontend/.env`; the web app's port is in `frontend/vite.config.js`.
- **"no stored data for …"**: download the regime first (Data Download tab, or `download-data` on the command line).
- **Binance errors**: requests are retried automatically; a persistent failure usually means the network blocks `api.binance.com` or `data.binance.vision`.

## Disclaimer

Backtest results are hypothetical. They leave out real-world frictions, past patterns may not persist, and cryptocurrency trading carries substantial risk. Use this project to learn and to test ideas, not as a basis for investing.
