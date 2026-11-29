"""Crypto Correlation System - engine.

How altcoins move after large Bitcoin moves, studied, trained, backtested and read live.

Modules
-------
data_loader     Binance public-data ingestion (zip -> Parquet), loading and deletion of the one-minute store
market          the coin ranking: every coin trading against USDT, by liquidity tier
ml_model        LightGBM classifiers, calibration and scores
pipeline        the four steps after the download: study of Bitcoin impacts, ranked patterns, strategies with
                a stop and three targets, live signals
desk            market context: backdrop, event risk, direction forecasts on hourly bars
jobs            background jobs for the web API

Nothing in this package is trading advice. All results are hypothetical.
"""

__version__ = "3.0.0"
