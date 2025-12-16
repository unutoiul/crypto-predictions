"""
Real-time price streaming via Binance WebSocket
Manages WebSocket connections, price buffers, and BTC movement detection
"""
import asyncio
import json
import logging
from collections import deque
from datetime import datetime, timedelta
from typing import Dict, Callable, Deque, Optional
import websockets
from binance.client import Client
import pandas as pd

from config import (
    TRACKED_ALTCOINS, BASE_SYMBOL, BINANCE_WS_BASE,
    PRICE_BUFFER_SIZE, BTC_MOVEMENT_THRESHOLD, 
    BTC_MOVEMENT_WINDOW, HISTORICAL_DATA_DAYS
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PriceTick:
    """Represents a single price tick"""
    def __init__(self, symbol: str, price: float, timestamp: float):
        self.symbol = symbol
        self.price = price
        self.timestamp = timestamp


class StreamManager:
    """Manages real-time WebSocket streams for BTC and altcoins"""
    
    def __init__(self):
        self.price_buffers: Dict[str, Deque[PriceTick]] = {}
        self.btc_movement_callbacks: list[Callable] = []
        self.running = False
        
        # Initialize buffers for all tracked symbols
        all_symbols = [BASE_SYMBOL] + TRACKED_ALTCOINS
        for symbol in all_symbols:
            self.price_buffers[symbol] = deque(maxlen=PRICE_BUFFER_SIZE)
        
        logger.info(f"StreamManager initialized for {len(all_symbols)} symbols")
    
    def register_btc_movement_callback(self, callback: Callable):
        """Register a callback to be called when BTC moves significantly"""
        self.btc_movement_callbacks.append(callback)
        logger.info(f"Registered BTC movement callback: {callback.__name__}")
    
    async def connect_websocket(self, symbols: list[str]):
        """Connect to Binance WebSocket for multiple symbols"""
        # Create stream names for all symbols
        streams = [f"{symbol.lower()}usdt@trade" for symbol in symbols]
        stream_url = f"{BINANCE_WS_BASE}/{'/'.join(streams)}"
        
        logger.info(f"Connecting to WebSocket: {len(symbols)} symbols")
        
        try:
            async with websockets.connect(stream_url) as websocket:
                self.running = True
                logger.info("WebSocket connected successfully")
                
                while self.running:
                    try:
                        message = await asyncio.wait_for(websocket.recv(), timeout=30.0)
                        data = json.loads(message)
                        await self._process_trade(data)
                    except asyncio.TimeoutError:
                        # Send ping to keep connection alive
                        await websocket.ping()
                    except Exception as e:
                        logger.error(f"Error processing message: {e}")
                        
        except Exception as e:
            logger.error(f"WebSocket connection error: {e}")
            self.running = False
    
    async def _process_trade(self, data: dict):
        """Process incoming trade data"""
        try:
            symbol = data['s'].replace('USDT', '')
            price = float(data['p'])
            timestamp = data['T'] / 1000.0  # Convert to seconds
            
            # Add to buffer
            tick = PriceTick(symbol, price, timestamp)
            self.price_buffers[symbol].append(tick)
            
            # Check for BTC movement
            if symbol == BASE_SYMBOL:
                await self._check_btc_movement()
                
        except KeyError as e:
            logger.warning(f"Missing key in trade data: {e}")
    
    async def _check_btc_movement(self):
        """Detect if BTC has moved significantly"""
        btc_buffer = self.price_buffers[BASE_SYMBOL]
        
        if len(btc_buffer) < 2:
            return
        
        # Get current price and price from N seconds ago
        current_tick = btc_buffer[-1]
        current_time = current_tick.timestamp
        
        # Find price from BTC_MOVEMENT_WINDOW seconds ago
        for tick in reversed(btc_buffer):
            time_diff = current_time - tick.timestamp
            if time_diff >= BTC_MOVEMENT_WINDOW:
                old_price = tick.price
                current_price = current_tick.price
                
                # Calculate percentage change
                pct_change = ((current_price - old_price) / old_price) * 100
                
                # Trigger callbacks if movement exceeds threshold
                if abs(pct_change) >= BTC_MOVEMENT_THRESHOLD:
                    movement_data = {
                        'timestamp': current_time,
                        'old_price': old_price,
                        'new_price': current_price,
                        'pct_change': pct_change,
                        'direction': 'up' if pct_change > 0 else 'down'
                    }
                    logger.info(f"BTC Movement detected: {pct_change:.2f}%")
                    
                    # Call all registered callbacks
                    for callback in self.btc_movement_callbacks:
                        try:
                            await callback(movement_data)
                        except Exception as e:
                            logger.error(f"Error in callback {callback.__name__}: {e}")
                break
    
    def get_latest_price(self, symbol: str) -> Optional[float]:
        """Get the latest price for a symbol"""
        buffer = self.price_buffers.get(symbol)
        if buffer and len(buffer) > 0:
            return buffer[-1].price
        return None
    
    def get_price_buffer(self, symbol: str) -> Deque[PriceTick]:
        """Get the price buffer for a symbol"""
        return self.price_buffers.get(symbol, deque())
    
    async def start(self):
        """Start the WebSocket stream manager"""
        all_symbols = [BASE_SYMBOL] + TRACKED_ALTCOINS
        logger.info(f"Starting StreamManager for {len(all_symbols)} symbols")
        await self.connect_websocket(all_symbols)
    
    def stop(self):
        """Stop the WebSocket stream manager"""
        logger.info("Stopping StreamManager")
        self.running = False


class HistoricalDataCollector:
    """Download historical data for model training"""
    
    def __init__(self):
        self.client = Client()
    
    def download_historical_data(self, symbol: str, days: int = HISTORICAL_DATA_DAYS) -> pd.DataFrame:
        """Download historical kline data from Binance"""
        logger.info(f"Downloading {days} days of historical data for {symbol}")
        
        # Calculate start time
        end_time = datetime.now()
        start_time = end_time - timedelta(days=days)
        
        # Fetch klines (1-minute interval)
        klines = self.client.get_historical_klines(
            symbol=f"{symbol}USDT",
            interval=Client.KLINE_INTERVAL_1MINUTE,
            start_str=start_time.strftime("%Y-%m-%d"),
            end_str=end_time.strftime("%Y-%m-%d")
        )
        
        # Convert to DataFrame
        df = pd.DataFrame(klines, columns=[
            'timestamp', 'open', 'high', 'low', 'close', 'volume',
            'close_time', 'quote_volume', 'trades', 'taker_buy_base',
            'taker_buy_quote', 'ignore'
        ])
        
        # Convert types
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df['close'] = df['close'].astype(float)
        df['volume'] = df['volume'].astype(float)
        df['high'] = df['high'].astype(float)
        df['low'] = df['low'].astype(float)
        df['open'] = df['open'].astype(float)
        
        # Keep only relevant columns
        df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]
        
        logger.info(f"Downloaded {len(df)} rows for {symbol}")
        return df
    
    def save_to_csv(self, df: pd.DataFrame, symbol: str, output_dir: str = './data'):
        """Save historical data to CSV"""
        import os
        os.makedirs(output_dir, exist_ok=True)
        
        filepath = os.path.join(output_dir, f"{symbol}_historical.csv")
        df.to_csv(filepath, index=False)
        logger.info(f"Saved historical data to {filepath}")


# Singleton instance
_stream_manager: Optional[StreamManager] = None

def get_stream_manager() -> StreamManager:
    """Get the singleton StreamManager instance"""
    global _stream_manager
    if _stream_manager is None:
        _stream_manager = StreamManager()
    return _stream_manager
