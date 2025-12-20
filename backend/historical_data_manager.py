"""
Historical Price Data Manager
Downloads and manages historical OHLCV data with live updates
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from collections import deque
import pandas as pd
from binance.client import Client
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class HistoricalDataManager:
    """Manages historical and real-time price data for charts"""
    
    def __init__(self, data_dir: str = './chart_data'):
        self.client = Client()
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        
        # In-memory cache: {symbol: deque of OHLCV candles}
        self.price_data: Dict[str, deque] = {}
        
        # Current candle being built (1-minute candles)
        self.current_candles: Dict[str, Dict] = {}
        
        # Max candles to keep in memory (24 hours of 1-min candles = 1440)
        self.max_candles = 1440
        
        logger.info("HistoricalDataManager initialized")
    
    async def download_historical_data(self, symbol: str, hours: int = 24) -> List[Dict]:
        """
        Download historical 1-minute candles from Binance
        
        Args:
            symbol: Trading pair (e.g., 'BTC', 'ETH')
            hours: Number of hours of historical data to download
            
        Returns:
            List of OHLCV candles
        """
        logger.info(f"Downloading {hours}h of historical data for {symbol}...")
        
        try:
            # Calculate time range
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)
            
            # Fetch klines from Binance (1-minute interval)
            klines = self.client.get_historical_klines(
                symbol=f"{symbol}USDT",
                interval=Client.KLINE_INTERVAL_1MINUTE,
                start_str=start_time.strftime("%Y-%m-%d %H:%M:%S"),
                end_str=end_time.strftime("%Y-%m-%d %H:%M:%S")
            )
            
            # Convert to OHLCV format for Highcharts
            candles = []
            for kline in klines:
                candle = {
                    'timestamp': int(kline[0]),  # Open time in ms
                    'open': float(kline[1]),
                    'high': float(kline[2]),
                    'low': float(kline[3]),
                    'close': float(kline[4]),
                    'volume': float(kline[5])
                }
                candles.append(candle)
            
            logger.info(f"Downloaded {len(candles)} candles for {symbol}")
            
            # Save to memory cache
            self.price_data[symbol] = deque(candles, maxlen=self.max_candles)
            
            # Save to disk
            self._save_to_disk(symbol, candles)
            
            return candles
            
        except Exception as e:
            logger.error(f"Error downloading historical data for {symbol}: {e}")
            return []
    
    def update_with_live_price(self, symbol: str, price: float, timestamp: float = None):
        """
        Update current 1-minute candle with live price tick
        
        Args:
            symbol: Trading pair
            price: Current price
            timestamp: Timestamp in milliseconds (None = now)
        """
        if timestamp is None:
            timestamp = int(datetime.now().timestamp() * 1000)
        
        # Get current minute timestamp (round down to minute)
        current_minute = int(timestamp / 60000) * 60000
        
        # Initialize current candle if needed
        if symbol not in self.current_candles:
            self.current_candles[symbol] = {
                'timestamp': current_minute,
                'open': price,
                'high': price,
                'low': price,
                'close': price,
                'volume': 0  # We don't have volume from simple price ticks
            }
        
        current_candle = self.current_candles[symbol]
        
        # Check if we've moved to a new minute
        if current_minute > current_candle['timestamp']:
            # Save completed candle
            if symbol not in self.price_data:
                self.price_data[symbol] = deque(maxlen=self.max_candles)
            
            self.price_data[symbol].append(current_candle.copy())
            
            # Start new candle
            self.current_candles[symbol] = {
                'timestamp': current_minute,
                'open': price,
                'high': price,
                'low': price,
                'close': price,
                'volume': 0
            }
            
            logger.debug(f"Completed 1-min candle for {symbol}: Close ${price:.2f}")
        else:
            # Update current candle
            current_candle['high'] = max(current_candle['high'], price)
            current_candle['low'] = min(current_candle['low'], price)
            current_candle['close'] = price
    
    def get_chart_data(self, symbol: str, limit: int = 100) -> List[Dict]:
        """
        Get chart data for a symbol
        
        Args:
            symbol: Trading pair
            limit: Number of recent candles to return
            
        Returns:
            List of OHLCV candles (most recent `limit` candles)
        """
        if symbol not in self.price_data:
            return []
        
        # Get last N candles
        candles = list(self.price_data[symbol])[-limit:]
        
        # Add current incomplete candle if exists
        if symbol in self.current_candles:
            candles.append(self.current_candles[symbol].copy())
        
        return candles
    
    def _save_to_disk(self, symbol: str, candles: List[Dict]):
        """Save candles to disk as JSON"""
        filepath = os.path.join(self.data_dir, f"{symbol}_chart_data.json")
        
        try:
            with open(filepath, 'w') as f:
                json.dump(candles, f)
            logger.debug(f"Saved {len(candles)} candles to {filepath}")
        except Exception as e:
            logger.error(f"Error saving chart data to disk: {e}")
    
    def _load_from_disk(self, symbol: str) -> Optional[List[Dict]]:
        """Load candles from disk"""
        filepath = os.path.join(self.data_dir, f"{symbol}_chart_data.json")
        
        if not os.path.exists(filepath):
            return None
        
        try:
            with open(filepath, 'r') as f:
                candles = json.load(f)
            logger.info(f"Loaded {len(candles)} candles from disk for {symbol}")
            return candles
        except Exception as e:
            logger.error(f"Error loading chart data from disk: {e}")
            return None
    
    async def initialize_all_symbols(self, symbols: List[str], hours: int = 24):
        """Download historical data for all symbols"""
        logger.info(f"Initializing historical data for {len(symbols)} symbols...")
        
        tasks = []
        for symbol in symbols:
            # Try loading from disk first
            disk_data = self._load_from_disk(symbol)
            
            if disk_data:
                self.price_data[symbol] = deque(disk_data, maxlen=self.max_candles)
                logger.info(f"Loaded {symbol} from disk cache")
            else:
                # Download if not cached
                task = self.download_historical_data(symbol, hours)
                tasks.append(task)
        
        # Download missing data in parallel
        if tasks:
            await asyncio.gather(*tasks)
        
        logger.info("Historical data initialization complete")
    
    def get_stats(self) -> Dict:
        """Get statistics about cached data"""
        return {
            'symbols_cached': len(self.price_data),
            'total_candles': sum(len(candles) for candles in self.price_data.values()),
            'symbols': list(self.price_data.keys())
        }


# Global instance
_data_manager: Optional[HistoricalDataManager] = None

def get_data_manager() -> HistoricalDataManager:
    """Get singleton instance"""
    global _data_manager
    if _data_manager is None:
        _data_manager = HistoricalDataManager()
    return _data_manager
