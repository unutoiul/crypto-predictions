"""
Training script for all altcoin models
Downloads historical data, engineers features, and trains models
"""
import sys
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).parent.parent / 'backend'
sys.path.insert(0, str(backend_dir))

import asyncio
import logging
from datetime import datetime

from stream_manager import HistoricalDataCollector
from feature_engineering import FeatureEngineer
from model_trainer import ModelTrainer
from config import TRACKED_ALTCOINS, BASE_SYMBOL, HISTORICAL_DATA_DAYS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def train_all_models():
    """Train models for all altcoins"""
    logger.info("=" * 80)
    logger.info("Starting Model Training Pipeline")
    logger.info("=" * 80)
    
    # Initialize components
    data_collector = HistoricalDataCollector()
    feature_engineer = FeatureEngineer()
    model_trainer = ModelTrainer()
    
    # Step 1: Download BTC historical data
    logger.info(f"\n[1/4] Downloading BTC historical data ({HISTORICAL_DATA_DAYS} days)...")
    btc_df = data_collector.download_historical_data(BASE_SYMBOL, HISTORICAL_DATA_DAYS)
    data_collector.save_to_csv(btc_df, BASE_SYMBOL)
    
    # Add technical indicators to BTC data
    logger.info("[2/4] Adding technical indicators to BTC data...")
    btc_df = feature_engineer.add_all_technical_indicators(btc_df)
    
    # Step 2: Train model for each altcoin
    logger.info(f"\n[3/4] Training models for {len(TRACKED_ALTCOINS)} altcoins...")
    
    all_metrics = []
    
    for i, symbol in enumerate(TRACKED_ALTCOINS, 1):
        logger.info(f"\n--- [{i}/{len(TRACKED_ALTCOINS)}] Processing {symbol} ---")
        
        try:
            # Download altcoin data
            logger.info(f"Downloading {symbol} data...")
            alt_df = data_collector.download_historical_data(symbol, HISTORICAL_DATA_DAYS)
            data_collector.save_to_csv(alt_df, symbol)
            
            # Add technical indicators
            logger.info(f"Adding technical indicators for {symbol}...")
            alt_df = feature_engineer.add_all_technical_indicators(alt_df)
            
            # Prepare training data (combine BTC and altcoin features)
            logger.info(f"Preparing training data for {symbol}...")
            training_df = feature_engineer.prepare_training_data(btc_df, alt_df, symbol)
            
            # Train models
            logger.info(f"Training models for {symbol}...")
            metrics = model_trainer.train_and_save_models(symbol, training_df)
            all_metrics.append(metrics)
            
            logger.info(f"✓ {symbol} complete!")
            logger.info(f"  Direction Accuracy: {metrics['direction_metrics']['accuracy']:.4f}")
            logger.info(f"  Fake Breakout F1: {metrics['fake_breakout_metrics']['f1_score']:.4f}")
            
        except Exception as e:
            logger.error(f"✗ Error training {symbol}: {e}")
            continue
    
    # Step 3: Summary
    logger.info("\n" + "=" * 80)
    logger.info("[4/4] Training Summary")
    logger.info("=" * 80)
    
    logger.info(f"\nSuccessfully trained models for {len(all_metrics)} / {len(TRACKED_ALTCOINS)} coins")
    
    # Print summary table
    logger.info("\nModel Performance Summary:")
    logger.info("-" * 80)
    logger.info(f"{'Symbol':<10} {'Dir Acc':<12} {'FB F1':<12} {'Samples':<12}")
    logger.info("-" * 80)
    
    for metrics in all_metrics:
        symbol = metrics['symbol']
        dir_acc = metrics['direction_metrics']['accuracy']
        fb_f1 = metrics['fake_breakout_metrics']['f1_score']
        samples = metrics['training_samples']
        
        logger.info(f"{symbol:<10} {dir_acc:<12.4f} {fb_f1:<12.4f} {samples:<12}")
    
    logger.info("-" * 80)
    
    # Calculate averages
    avg_dir_acc = sum(m['direction_metrics']['accuracy'] for m in all_metrics) / len(all_metrics)
    avg_fb_f1 = sum(m['fake_breakout_metrics']['f1_score'] for m in all_metrics) / len(all_metrics)
    
    logger.info(f"{'AVERAGE':<10} {avg_dir_acc:<12.4f} {avg_fb_f1:<12.4f}")
    logger.info("=" * 80)
    
    logger.info("\n✓ Training pipeline complete!")
    logger.info(f"Models saved in ./models/")
    logger.info(f"Historical data saved in ./data/")


if __name__ == "__main__":
    asyncio.run(train_all_models())
