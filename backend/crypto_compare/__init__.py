"""Crypto Currency Compare - research engine.

A backtesting framework that detects and tests lagged price transmission from
Bitcoin (BTC) to altcoins, following Kurihara & Matsumoto (2026), "Price
Transmission from Bitcoin to Altcoins: High-Frequency Evidence and Implications
for Trading Strategy" (Asia-Pacific Financial Markets).

Modules
-------
data_loader     Binance public-data ingestion (zip -> Parquet), aligned panels
preprocessing   log returns, strictly lagged features, labels, ATR, spread estimate
stats_analysis  cross-correlation, ISI, Granger causality, VAR / impulse responses
ml_model        LightGBM entry / hold classifiers
strategy        lag-strategy simulation, execution models, exit variants
metrics         performance metrics, Deflated Sharpe Ratio, PBO (CSCV)
backtest        in-sample threshold search, out-of-sample tests, controls, walk-forward
report          HTML / CSV reports
market          live market screen: liquidity tiers, reaction of every coin to the leaders
desk            trade desk: market backdrop, event risk, direction forecasts on hourly bars
pipeline        the four steps: study of Bitcoin impacts, ranked patterns, strategies with a stop and three
                targets, live signals
cli             command line interface (``python -m crypto_compare``)

Nothing in this package is trading advice. All results are hypothetical.
"""

__version__ = "2.0.0"
