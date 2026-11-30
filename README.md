# Crypto Correlation System

A local web app for studying how altcoins move after large Bitcoin moves, and for testing whether that can be traded.

The app is a pipeline of steps that read each other's results: a **download** of one-minute price history, a **study** of how chosen coins respond to large Bitcoin moves, a **training** that ranks named patterns and learns the probability behind each signal, a **backtest** that builds a stop-loss and three take-profit levels for the patterns you pick, and a **live dashboard** that reads the strategy you built on the bars that have just closed. Every result is tested on months that played no part in producing it, and says plainly whether it has a tested edge.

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
| **1 Data Download** | *Download price history* fetches bars for Bitcoin and the coins you choose from the Binance public data archive, in two lengths kept apart: one-minute bars, which the 1m, 5m, 10m and 15m timeframes are built from, and one-second bars for the 1s timeframe (sixty times the data: a month of five coins is 13 million bars and about 150 MB; download the weeks you want to study). Two years of one-minute bars for a dozen coins are about 400 MB and take ten minutes; everything since each coin was listed can be fetched too. The tab lists what is stored of either length, where you can delete what you no longer need. You pick the coins from a table of every coin trading against USDT on Binance, ranked by its 24-hour trade count and marked high (top 10), mid (11 to 50) or low liquidity; filter by tier, sort by price, change, volume or trades, tick to add. This is the only download steps 2 to 5 need. |
| **2 Analysis** | The study. From the stored coins, for the period and timeframes you choose (1s, 1m, 5m, 10m, 15m; nothing longer, because a coin follows Bitcoin within seconds to minutes) it finds every *impact*, a Bitcoin bar of at least a chosen number of times its usual move (any number from 1 to 10 in tenths; 2.5 to start with), and measures what each coin did in that bar, in the first five minutes after it closed, and over the 1 to 24 bars after the entry. The entry is chosen in the form: at the close of the bar, or one or two minutes after it; on one-second bars, one to ten seconds after it. A study is built either from one-minute bars (up to two years) or, when 1s is among its timeframes, from one-second bars (up to 62 days). On one-second bars the usual move of a second is taken from the usual move of a minute, divided by the square root of sixty: inside a second a price mostly does not move at all, so its median move says nothing about what a large move is. The study also runs the minute-by-minute tests of the paper the app follows (cross-correlation five minutes either side, the immediate sensitivity indicator, a Granger test in both directions, and whether the less-traded coins follow later) and names the coins that follow Bitcoin late. The form shows the liquidity tier of every stored coin. Before the study runs, a table under the number shows what it gives on the stored Bitcoin bars for each timeframe: how large the smallest impact is, how many impacts there are and how many a day, and whether Training and Backtest will have enough of them (`/api/pipeline/impacts`). Saved studies are listed; training starts from one of them. |
| **3 Training** | Takes a saved study. Sorts every case into 16 named patterns per timeframe (the coin lags, keeps pace, overshoots or goes the other way; Bitcoin makes a new extreme, an outsized move on heavy volume, moves with or against its trend), trades each pattern on months it was not fitted to, and ranks them best first, with its result before and after costs. A table compares the timeframes: how long a trade lasts on each, how far a coin typically moves in that time, and how the cost weighs against it. A model per timeframe learns the probability that the coin goes on in Bitcoin's direction. The best two patterns of every timeframe are ticked for the backtest to start with, so no timeframe drops out on the way to the live screen; change the ticks as you like. |
| **4 Backtest** | Takes the ticked patterns of a training. For each one it searches 4,000 trade plans (buy or sell, stop-loss, three take-profit levels, a holding time of 1 to 24 bars, stop moved to the entry or not, with or without the model's backing) and tests the result walk-forward on the one-minute path. One click tests each pattern on every timeframe. The result is a saved strategy. |
| **5 Live Dashboard** | Takes a saved strategy and the timeframes to watch. *Signals* shows Bitcoin against the impact threshold, and for every coin that shows one of the strategy's patterns a BUY or SELL with its probability, entry, stop and three targets as prices, followed bar by bar the way the backtest traded them (the same entry, one trade of a pattern per coin at a time); a trade plan sizes the position; a board lists the chance of a rise for every coin after the last impact. *Market context* holds the backdrop gauges, the event calendar and the longer-horizon forecasts of the trade desk. Nothing places orders. |

Downloads, studies, trainings and backtests run as background jobs; their progress lines go to the Activity Log.

For your first run: in **Data Download** choose coins and *2 years* and press *Download*. In **Analysis** press *Run the study* (a minute and a half with 1-minute bars). In **Training** press *Start training* (about five minutes with 1-minute bars). Tick patterns in the ranking, open **Backtest** and press *Build and test*. Then open **Live Dashboard**: the strategy you built is read every twenty seconds.

## The steps

**How they are connected.** A study fixes the coins, the period, the timeframes, the impact threshold and the entry. A training is made from one study and carries its id; a strategy is made from one training and carries both ids; the live read-out is made from one strategy. Each is saved under `backend/reports/pipeline/` and listed in its tab, and a document cannot be deleted while something built on it exists. One chain is in view at a time and it is the same on every tab: opening a study, a training or a strategy brings the documents it was made from, and the newest one made from it, with it. The trail under each page title shows that chain and the bars each step carries. A job keeps being followed while another tab is open.

**How a result is tested.** A trade is entered where the study says: one minute after the bar closes by default, so no result assumes a price that was gone when a person could see the signal; at the close of the bar when you want to know what a program could do. It is held for a number of bars counted from that entry, the same clock in training, backtest and the live read-out, and a round-trip cost (0.25% by default) is taken off every trade. The first 120 days only train. After that each 30-day month is scored with what was known before it began: the direction a pattern is traded in, the model, and the trade plan are all picked on earlier months only. A stop and a target touched in the same minute count as the stop. A result has a *tested edge* only if it pays at least half the cost again per trade, by three standard errors (with all trades of a day counted as one observation), in 60% of the test months, over at least 60 days.

**What the first run found** (BTC against ETH, SOL, XRP, BNB, DOGE, LINK, LTC, SUI, PEPE, TRX, NEAR, UNI, ZEC; December 2024 to November 2026; 23,045 impacts, 298,961 cases, 21 test months):

| Bars | Model skill (0.5 = coin flip) | Patterns with a tested edge | Strategies built on the best patterns, per trade after costs |
|---|---|---|---|
| 5 minutes | 0.514 | 0 of 16 | −0.20% (2,184 trades) |
| 15 minutes | 0.510 | 0 of 16 | −0.30% (3,034 trades) |
| 30 minutes (no longer a timeframe) | 0.496 | 0 of 16 | −0.22% (7,447 trades) |
| 1 hour (no longer a timeframe) | 0.520 | 0 of 16 | −0.51% (4,089 trades) |

A two-year study on one-minute bars gave the same answer: model skill 0.53, no pattern with a tested edge.

What this says:

- **For liquid coins, what follows a Bitcoin impact is close to a coin flip.** In the impact bar itself the coins move about 1.3 times as far as Bitcoin. Afterwards the average move is a few hundredths of a percent, and the model cannot tell which coins will go on and which will turn back.
- **No pattern and no strategy passed the test.** The best pattern, buying after Bitcoin drops with its trend on 30-minute bars, made +0.18% a trade after costs in 14 of 21 months, with a reliability of 1.2 where 3 is required. Repeating the training with a 0.10% cost leaves none either (the same pattern: +0.33%, reliability 2.2).
- **A stop and three targets do not create an edge.** They change how a trade ends, not whether the signal behind it is right. Picked with hindsight, the best plans break even; picked each month from the months before, they lose about the cost.
- **The live percentages are honest about it.** The screen shows the probability as forecasts like it turned out in the test, so every signal reads between 45% and 55%, and every signal is marked “no tested edge”.
- **Where an edge was found** is the 24-hour forecast of the trade desk (below), not the minutes after an impact.

**What the paper's coins show.** The app follows Kurihara and Matsumoto (2026), *Price Transmission from Bitcoin to Altcoins* (`documentation/`): Bitcoin's moves reach the least-traded coins with a delay, and the more a coin is traded the sooner it answers. The study reproduces their tests. On their coins and their bull period (25 February to 25 March 2024) the Granger statistics match the paper's Table 3 (BTC to QKC 706.6 against 706.5, to GNO 2,109 against 2,109, to ETH 30.4 against 30.4), ETH and LTC answer inside the same minute, and QKC, GNO, PIVX, CITY and BIFI make about half of their answer in the minutes after. Over February 2024 to March 2025, on 1-minute bars, those five coins moved a further 0.04% Bitcoin's way in the minute after an impact bar closed and 0.07% within five minutes; ETH and LTC, nothing. Trained with the entry at the close and the paper's cost of 0.04% a round trip, 4 of 80 patterns have a tested edge, three of them on 1-minute bars (the best: selling after a Bitcoin drop when the coin went the other way, +0.07% a trade after costs, in 10 of 10 test months). With 0.25% none has: the same pattern makes +0.11% before costs. The paper's fee leaves out the spread, which is wide on coins this thinly traded, so read its result as the size of the delay, not as a profit to expect.

**Seconds.** A month of one-second bars is too short to test month by month, so a history shorter than the first training span plus two test months is tested the way the paper tests it, week by week: the first 40% of the period only trains, each following week is scored with what was known before it, and an edge needs trades on 60% of the tested days. On March 2024 (BTC against ETH, QKC, PIVX, GNO; 108,500 one-second impacts) the second-by-second tests show ETH making 27% of its answer after the same second and the three thin coins nearly all of theirs. Twelve seconds after a one-second impact the best patterns are 0.02% ahead before costs: the direction is right, the move is smaller than even the paper's 0.04% cost. The same study's 1-minute bars, entered one second after the bar closes, make 0.14% before costs. A one-second trade is held for at most 24 bars, so 24 seconds; holding a one-second signal for minutes is not built. The Live Dashboard does not watch 1s bars: that needs a program on a streaming feed, not a screen that asks every twenty seconds. Tick-by-tick trades are not downloaded or used: Binance publishes them (aggTrades: 812 MB a month for BTC, 13 MB for QKC) but not the order book, and without quotes a thin coin's ticks show little that its one-second bars do not.

The settings are under `pipeline:` in `backend/config/default.yaml` (suggested coins, timeframes, threshold, cost, test months, the model, the grid of stops, targets and holding times).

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

## Tests

```
cd backend
venv\Scripts\python -m pytest
```

A few minutes, no network needed. They run on a synthetic market with planted relationships, so the correct answers are known. Among other things they check that:

- microsecond and millisecond Binance timestamps parse to the same bars, and archive checksums are verified;
- the coin ranking cuts the liquidity tiers and leaves out pegged assets, tokenised stocks and delisted pairs;
- the trade desk finds a planted one-hour lag and calls it an edge, finds nothing in pure noise, and never lets an input use a bar that closes later;
- the steps find a planted six-minute follow-through from study to live signal and call it an edge, find nothing when the coins are unrelated, never let an input see past the close of the impact bar, and resolve a stop and a target in the same minute as the stop;
- every API route works, including path-traversal attempts on document and file names.

## Configuration

`backend/config/default.yaml` holds every setting with comments, in two sections: `pipeline` (the steps) and `desk` (market context). To change something, copy the keys you need into your own file (see `config/example_config.yaml`) and set the `CC_CONFIG` environment variable to its path.

Other environment variables: `BINANCE_API_BASE`, `API_PORT` (in `backend/.env`), `CC_DATA_DIR`, `CC_REPORTS_DIR`, and `CC_DISABLE_NUMBA=1` to run the trade-path loops without Numba.

## Project layout

```
backend/
  main.py                 FastAPI app (start here)
  settings.py             environment / .env loading
  http_client.py          shared HTTP session with retries for Binance calls
  routes/
    data_routes.py        the download of one-minute or one-second bars (a background job)
    market_routes.py      live coin ranking by liquidity tier
    pipeline_routes.py    the steps: stored data, studies, trainings, strategies, live signals
    desk_routes.py        trade desk: forecasts, market backdrop, events (Live Dashboard, Market context)
    jobs_routes.py        background job status and logs
  crypto_compare/         the engine
    data_loader.py        download, checksum, Parquet store, deletion
    market.py             the coin ranking: liquidity tiers
    ml_model.py           LightGBM wrapper
    pipeline/             the steps: bars.py (the path of minutes or seconds and the timeframes built from it), events.py
                          (impacts, inputs, patterns, outcomes), delay.py (the paper's minute-by-minute tests),
                          analysis.py (study), preview.py (what a threshold gives), training.py (pattern ranking
                          and the model), builder.py (stop and three targets, walk-forward), live.py, store.py
    desk/                 trade desk: feeds.py (public data sources), bars.py (hourly store), forecast.py
                          (direction models and their walk-forward test), backdrop.py, events.py
    jobs.py               background jobs for the API
  config/                 default.yaml, example_config.yaml, events.yaml (dates of scheduled releases)
  tests/                  pytest suite
  data/                   downloads (not in git)
  reports/                studies, trainings, strategies and desk models (not in git)
frontend/
  src/App.jsx             tabs and connection indicator
  src/pages/              one file per tab: DataDownload, Study (Analysis), Patterns (Training), Strategies (Backtest),
                          LiveDashboard
  src/components/         common/ (shared building blocks), pipeline/ (the steps), desk/, data/
  src/theme/              colors.js, theme.js (MUI), charts.js (Highcharts), heat.js, typography.js
  src/services/api.js     the only API client
  src/hooks/, src/utils/  background-job polling, the saved studies, trainings and strategies shared by the steps;
                          formatting, the coin table
  scripts/check-colors.mjs  enforces the colour rule below
documentation/            background reading
```

## Theme and colours

`frontend/src/theme/colors.js` is the only place a colour is written. Change a value there and the interface, the charts and the heat tables follow.

- In components, use theme names (`color: 'text.secondary'`, `bgcolor: 'success.main'`) or `useTheme()` for hand-drawn SVG.
- For charts, use `theme/charts.js` (shared style and chart builders) and `theme/heat.js` (heat-table scales).
- Only files in `src/theme/` import `colors.js`. Run `npm run check:colors` in `frontend` to verify both rules.

## Known limits

- Execution is modelled from one-minute bars, or one-second bars in a study with the 1s timeframe. Tick-level or order-book simulation is not implemented.
- The coin table leaves out pegged assets by name (`PEGGED_ASSETS` in `backend/crypto_compare/market.py`) and tokenised stocks and ETFs by Binance's trading group (`TOKENISED_GROUP` in `backend/routes/market_routes.py`, as observed in November 2026). If Binance renumbers that group, stock tokens such as TSLAB reappear in the low-liquidity tier until the constant is updated.
- The trade desk reads free public sources (Binance, alternative.me, DefiLlama, CoinGecko, Yahoo Finance, ForexFactory). A source that does not answer is named on the page and left out of the score; the Yahoo Finance endpoint is unofficial and can change without notice.
- The desk's forecasts are fixed when an hour closes and are tested with an entry at the next hour's first price. Acting later in the hour, or on a coin whose spread is wider than assumed, is outside what was tested.
- The market backdrop uses fixed rules of thumb, not fitted thresholds. The page shows what followed each backdrop in the stored history; with weekly outcomes that is under two hundred independent observations.
- Background jobs live in the server's memory: restarting the backend forgets running jobs. Finished studies, trainings and strategies stay on disk.
- The steps test on the coins you choose. Coins chosen because they are large today were not all large two years ago, which flatters past results; none passed anyway.
- In the backtest a signal is entered one minute after its bar closes and the path is read from one-minute bars. The live read-out follows a trade on bars of its own timeframe, so a stop and a target inside one bar count as the stop: live outcomes of short trades read a little worse than the backtest would score them.
- A SELL needs a futures or margin account, where fees and funding differ from the spot cost assumed. On a spot account read it as: do not hold this coin now.
- Signals of one impact are one bet on the market repeated across the coins, not independent bets. The reliability figure allows for that; a position size per signal does not.

## Troubleshooting

- **"Disconnected" in the top-right corner**: the backend is not running. Start it with `venv\Scripts\python main.py` in `backend`.
- **Port already in use**: change `API_PORT` in `backend/.env` and `VITE_API_URL` in `frontend/.env`; the web app's port is in `frontend/vite.config.js`.
- **"no stored one-minute bars for …"** in Analysis: download the coin in the Data Download tab first.
- **Binance errors**: requests are retried automatically; a persistent failure usually means the network blocks `api.binance.com` or `data.binance.vision`.

## Disclaimer

Backtest results are hypothetical. They leave out real-world frictions, past patterns may not persist, and cryptocurrency trading carries substantial risk. Use this project to learn and to test ideas, not as a basis for investing.
