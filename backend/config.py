"""
Configuration management for the crypto prediction system
"""
import os
from typing import List
from dotenv import load_dotenv

load_dotenv()

# Tracked Altcoins (Top 20 by market cap)
TRACKED_ALTCOINS: List[str] = [
    'ETH', 'BNB', 'XRP', 'ADA', 'SOL', 'DOGE',  # Major
    'AVAX', 'MATIC', 'LINK', 'UNI',             # DeFi
    'DOT', 'SHIB', 'LTC', 'ATOM', 'ETC',        # Others
    'FIL', 'TRX', 'OKB', 'NEAR', 'APT'
]

# Base symbol for correlation analysis
BASE_SYMBOL = 'BTC'

# Binance WebSocket Configuration
BINANCE_WS_BASE = "wss://stream.binance.com:9443/ws"
BINANCE_API_BASE = "https://api.binance.com/api/v3"

# BTC Movement Detection
BTC_MOVEMENT_THRESHOLD = 0.1  # 0.1% movement in 10 seconds
BTC_MOVEMENT_WINDOW = 10      # seconds

# Price Buffer Configuration
PRICE_BUFFER_SIZE = 1000      # Keep last 1000 price ticks in memory
HISTORICAL_DATA_DAYS = 90     # Download 90 days for training

# Model Configuration
MODEL_TYPE = 'xgboost'        # 'xgboost', 'lightgbm', or 'random_forest'
MODEL_DIR = './models'
MODEL_INFERENCE_TIMEOUT_MS = 10  # Max 10ms per prediction

# Feature Engineering
CORRELATION_WINDOWS = [60, 300, 900]  # 1-min, 5-min, 15-min in seconds
RSI_PERIOD = 14
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9

# Signal Generation
CONFIDENCE_THRESHOLDS = {
    'high': 0.7,    # >70% probability = high confidence
    'medium': 0.5,  # 50-70% = medium confidence
    'low': 0.3      # <50% = low confidence
}

FAKE_BREAKOUT_THRESHOLDS = {
    'safe': 0.2,      # <20% fake probability = safe
    'caution': 0.5,   # 20-50% = caution
    'high_risk': 1.0  # >50% = high risk
}

# API Configuration
API_HOST = os.getenv('API_HOST', '0.0.0.0')
API_PORT = int(os.getenv('API_PORT', '8000'))
CORS_ORIGINS = os.getenv('CORS_ORIGINS', 'http://localhost:5173,http://localhost:3000').split(',')

# Redis Configuration (Optional)
REDIS_ENABLED = os.getenv('REDIS_ENABLED', 'false').lower() == 'true'
REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.getenv('REDIS_PORT', '6379'))
REDIS_DB = int(os.getenv('REDIS_DB', '0'))

# Logging
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
