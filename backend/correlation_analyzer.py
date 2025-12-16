"""
Real-time correlation analysis and breakout detection
Analyzes patterns between BTC and altcoins, detects breakouts and fake breakouts
"""
import numpy as np
import pandas as pd
from scipy import stats
from collections import deque
from typing import Dict, List, Optional, Tuple
import logging

from stream_manager import StreamManager, PriceTick
from config import CORRELATION_WINDOWS, TRACKED_ALTCOINS, BASE_SYMBOL

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class CorrelationAnalyzer:
    """Analyze real-time correlations and detect breakout patterns"""
    
    def __init__(self, stream_manager: StreamManager):
        self.stream_manager = stream_manager
        self.correlation_cache: Dict[str, Dict[int, float]] = {}
        
        # Initialize correlation cache for all altcoins
        for symbol in TRACKED_ALTCOINS:
            self.correlation_cache[symbol] = {window: 0.0 for window in CORRELATION_WINDOWS}
    
    def calculate_rolling_correlation(self, symbol: str, window_seconds: int) -> float:
        """
        Calculate rolling correlation between BTC and altcoin over specified window
        Returns: correlation coefficient (-1 to 1)
        """
        btc_buffer = self.stream_manager.get_price_buffer(BASE_SYMBOL)
        alt_buffer = self.stream_manager.get_price_buffer(symbol)
        
        if len(btc_buffer) < 2 or len(alt_buffer) < 2:
            return 0.0
        
        try:
            # Get prices within the time window
            current_time = btc_buffer[-1].timestamp
            start_time = current_time - window_seconds
            
            # Extract prices for the window
            btc_prices = [tick.price for tick in btc_buffer if tick.timestamp >= start_time]
            alt_prices = [tick.price for tick in alt_buffer if tick.timestamp >= start_time]
            
            # Need at least 10 data points for meaningful correlation
            min_length = min(len(btc_prices), len(alt_prices))
            if min_length < 10:
                return 0.0
            
            # Align arrays to same length
            btc_prices = btc_prices[-min_length:]
            alt_prices = alt_prices[-min_length:]
            
            # Calculate Pearson correlation
            correlation, _ = stats.pearsonr(btc_prices, alt_prices)
            
            # Update cache
            self.correlation_cache[symbol][window_seconds] = correlation
            
            return correlation
            
        except Exception as e:
            logger.error(f"Error calculating correlation for {symbol}: {e}")
            return 0.0
    
    def get_all_correlations(self) -> Dict[str, Dict[int, float]]:
        """Get current correlations for all altcoins across all windows"""
        for symbol in TRACKED_ALTCOINS:
            for window in CORRELATION_WINDOWS:
                self.calculate_rolling_correlation(symbol, window)
        
        return self.correlation_cache
    
    def classify_btc_movement(self, btc_movement_data: dict) -> str:
        """
        Classify BTC movement pattern
        Returns: 'sharp_spike', 'gradual_rise', 'sharp_dump', 'gradual_decline'
        """
        pct_change = btc_movement_data['pct_change']
        
        # Check velocity (how fast the change happened)
        # For now, use the window duration from config (10 seconds)
        # Sharp = >0.3% in 10 seconds, Gradual = 0.1-0.3%
        
        if abs(pct_change) >= 0.3:
            if pct_change > 0:
                return 'sharp_spike'
            else:
                return 'sharp_dump'
        else:
            if pct_change > 0:
                return 'gradual_rise'
            else:
                return 'gradual_decline'
    
    def detect_breakout(self, symbol: str) -> Optional[Dict]:
        """
        Detect if price is breaking resistance/support levels
        Returns: breakout info if detected, None otherwise
        """
        buffer = self.stream_manager.get_price_buffer(symbol)
        
        if len(buffer) < 100:
            return None
        
        try:
            # Get recent prices
            prices = [tick.price for tick in buffer]
            recent_prices = prices[-100:]
            current_price = prices[-1]
            
            # Calculate resistance and support levels (simple version using max/min)
            resistance = np.percentile(recent_prices, 95)
            support = np.percentile(recent_prices, 5)
            
            # Check if breaking out
            if current_price > resistance:
                return {
                    'type': 'upward_breakout',
                    'level': resistance,
                    'current_price': current_price,
                    'symbol': symbol
                }
            elif current_price < support:
                return {
                    'type': 'downward_breakout',
                    'level': support,
                    'current_price': current_price,
                    'symbol': symbol
                }
                
        except Exception as e:
            logger.error(f"Error detecting breakout for {symbol}: {e}")
        
        return None
    
    def analyze_fake_breakout_indicators(self, symbol: str, breakout_type: str) -> Tuple[float, str]:
        """
        Analyze indicators that suggest a fake breakout (bull/bear trap)
        Returns: (fake_probability, breakout_classification)
        fake_probability: 0.0-1.0 where 1.0 = definitely fake
        breakout_classification: 'genuine', 'bull_trap', 'bear_trap'
        """
        buffer = self.stream_manager.get_price_buffer(symbol)
        
        if len(buffer) < 50:
            return 0.5, 'genuine'  # Not enough data, neutral
        
        try:
            # Extract recent data
            recent_ticks = list(buffer)[-50:]
            prices = [tick.price for tick in recent_ticks]
            
            # Feature 1: Volume analysis (simplified - using price volatility as proxy)
            # Low volatility during breakout = likely fake
            price_volatility = np.std(prices) / np.mean(prices)
            low_volume_indicator = 1.0 if price_volatility < 0.001 else 0.0
            
            # Feature 2: Speed of reversal
            # Check if price is already reversing
            current_price = prices[-1]
            price_5_ticks_ago = prices[-5] if len(prices) >= 5 else current_price
            reversal_pct = ((current_price - price_5_ticks_ago) / price_5_ticks_ago) * 100
            
            reversal_indicator = 0.0
            if breakout_type == 'upward_breakout' and reversal_pct < -0.1:
                # Price going down after upward breakout = possible bull trap
                reversal_indicator = min(abs(reversal_pct) / 0.5, 1.0)
            elif breakout_type == 'downward_breakout' and reversal_pct > 0.1:
                # Price going up after downward breakout = possible bear trap
                reversal_indicator = min(abs(reversal_pct) / 0.5, 1.0)
            
            # Feature 3: Historical pattern matching (simplified)
            # Check if similar breakouts in past failed
            # For now, use a heuristic based on recent price action
            recent_highs = [p for p in prices if p > np.percentile(prices, 90)]
            recent_lows = [p for p in prices if p < np.percentile(prices, 10)]
            
            historical_fake_indicator = 0.0
            if breakout_type == 'upward_breakout' and len(recent_highs) > 3:
                # Multiple failed attempts to break higher = likely fake
                historical_fake_indicator = 0.6
            elif breakout_type == 'downward_breakout' and len(recent_lows) > 3:
                # Multiple failed attempts to break lower = likely fake
                historical_fake_indicator = 0.6
            
            # Combine indicators (weighted average)
            fake_probability = (
                low_volume_indicator * 0.3 +
                reversal_indicator * 0.5 +
                historical_fake_indicator * 0.2
            )
            
            # Classify breakout type
            if fake_probability > 0.5:
                if breakout_type == 'upward_breakout':
                    classification = 'bull_trap'
                else:
                    classification = 'bear_trap'
            else:
                classification = 'genuine'
            
            return fake_probability, classification
            
        except Exception as e:
            logger.error(f"Error analyzing fake breakout for {symbol}: {e}")
            return 0.5, 'genuine'
    
    def extract_realtime_features(self, symbol: str, btc_movement_data: dict) -> Dict:
        """
        Extract all features for ML model in <50ms
        Returns: feature dictionary ready for model input
        """
        try:
            # Get correlations
            correlations = {
                f'corr_{window}s': self.calculate_rolling_correlation(symbol, window)
                for window in CORRELATION_WINDOWS
            }
            
            # BTC movement features
            btc_features = {
                'btc_pct_change': btc_movement_data['pct_change'],
                'btc_direction': 1.0 if btc_movement_data['direction'] == 'up' else -1.0,
                'btc_pattern': self.classify_btc_movement(btc_movement_data)
            }
            
            # Altcoin volatility
            alt_buffer = self.stream_manager.get_price_buffer(symbol)
            if len(alt_buffer) >= 20:
                recent_prices = [tick.price for tick in list(alt_buffer)[-20:]]
                volatility = np.std(recent_prices) / np.mean(recent_prices)
            else:
                volatility = 0.0
            
            # Breakout detection
            breakout_info = self.detect_breakout(symbol)
            breakout_features = {
                'has_breakout': 1.0 if breakout_info else 0.0,
                'breakout_type': breakout_info['type'] if breakout_info else 'none'
            }
            
            # Volume proxy (using number of ticks in last minute as proxy)
            volume_proxy = len([t for t in alt_buffer if t.timestamp >= (alt_buffer[-1].timestamp - 60)])
            
            # Combine all features
            features = {
                **correlations,
                **btc_features,
                'alt_volatility': volatility,
                **breakout_features,
                'volume_proxy': volume_proxy,
                'symbol': symbol
            }
            
            return features
            
        except Exception as e:
            logger.error(f"Error extracting features for {symbol}: {e}")
            return {}
    
    def get_correlation_matrix(self) -> pd.DataFrame:
        """
        Get correlation matrix for visualization
        Returns: DataFrame with symbols as index and correlation windows as columns
        """
        data = []
        for symbol in TRACKED_ALTCOINS:
            row = {'symbol': symbol}
            for window in CORRELATION_WINDOWS:
                corr = self.correlation_cache.get(symbol, {}).get(window, 0.0)
                row[f'{window}s'] = corr
            data.append(row)
        
        return pd.DataFrame(data)
