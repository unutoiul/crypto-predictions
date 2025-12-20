"""
Feature engineering for ML models
Creates technical indicators and prepares features for training
"""
import pandas as pd
import numpy as np
from typing import Dict, List
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class FeatureEngineer:
    """Create features for ML models from price data"""
    
    def __init__(self):
        self.rsi_period = 14
        self.macd_fast = 12
        self.macd_slow = 26
        self.macd_signal = 9
    
    def calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calculate Relative Strength Index"""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    def calculate_macd(self, prices: pd.Series) -> Dict[str, pd.Series]:
        """Calculate MACD indicator"""
        ema_fast = prices.ewm(span=self.macd_fast, adjust=False).mean()
        ema_slow = prices.ewm(span=self.macd_slow, adjust=False).mean()
        
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=self.macd_signal, adjust=False).mean()
        histogram = macd_line - signal_line
        
        return {
            'macd': macd_line,
            'macd_signal': signal_line,
            'macd_histogram': histogram
        }
    
    def calculate_bollinger_bands(self, prices: pd.Series, period: int = 20, std_dev: int = 2) -> Dict[str, pd.Series]:
        """Calculate Bollinger Bands"""
        sma = prices.rolling(window=period).mean()
        std = prices.rolling(window=period).std()
        
        upper_band = sma + (std * std_dev)
        lower_band = sma - (std * std_dev)
        
        return {
            'bb_upper': upper_band,
            'bb_middle': sma,
            'bb_lower': lower_band
        }
    
    def calculate_moving_averages(self, prices: pd.Series) -> Dict[str, pd.Series]:
        """Calculate various moving averages"""
        return {
            'sma_5': prices.rolling(window=5).mean(),
            'sma_10': prices.rolling(window=10).mean(),
            'sma_20': prices.rolling(window=20).mean(),
            'ema_5': prices.ewm(span=5, adjust=False).mean(),
            'ema_10': prices.ewm(span=10, adjust=False).mean(),
            'ema_20': prices.ewm(span=20, adjust=False).mean()
        }
    
    def calculate_price_changes(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate percentage changes and momentum"""
        df['pct_change_1'] = df['close'].pct_change(1) * 100
        df['pct_change_5'] = df['close'].pct_change(5) * 100
        df['pct_change_10'] = df['close'].pct_change(10) * 100
        
        # Momentum
        df['momentum'] = df['close'] - df['close'].shift(10)
        
        # Volatility
        df['volatility'] = df['close'].rolling(window=20).std() / df['close'].rolling(window=20).mean()
        
        return df
    
    def calculate_lagged_features(self, df: pd.DataFrame, lags: List[int] = [1, 2, 3, 5, 10]) -> pd.DataFrame:
        """Create lagged features"""
        for lag in lags:
            df[f'close_lag_{lag}'] = df['close'].shift(lag)
            df[f'volume_lag_{lag}'] = df['volume'].shift(lag)
        
        return df
    
    def add_all_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add essential technical indicators: RSI, 200-day MA, Bollinger Bands, Price Action"""
        logger.info(f"Adding technical indicators to {len(df)} rows")
        
        # RSI (14-period)
        df['rsi'] = self.calculate_rsi(df['close'], self.rsi_period)
        logger.info("✓ RSI calculated")
        
        # 200-day Moving Average (critical support/resistance level)
        df['ma_200'] = df['close'].rolling(window=200).mean()
        logger.info("✓ 200-day MA calculated")
        
        # Additional shorter MAs for price action context
        df['ma_50'] = df['close'].rolling(window=50).mean()
        df['ma_20'] = df['close'].rolling(window=20).mean()
        
        # Bollinger Bands (20-period, 2 std dev)
        bb_dict = self.calculate_bollinger_bands(df['close'], period=20, std_dev=2)
        df['bb_upper'] = bb_dict['bb_upper']
        df['bb_middle'] = bb_dict['bb_middle']
        df['bb_lower'] = bb_dict['bb_lower']
        
        # Bollinger Band Width (volatility indicator)
        df['bb_width'] = (df['bb_upper'] - df['bb_lower']) / df['bb_middle']
        
        # Price position relative to Bollinger Bands
        df['bb_position'] = (df['close'] - df['bb_lower']) / (df['bb_upper'] - df['bb_lower'])
        logger.info("✓ Bollinger Bands calculated")
        
        # Price Action Features
        # 1. Percentage changes (momentum)
        df['pct_change_1'] = df['close'].pct_change(1) * 100
        df['pct_change_5'] = df['close'].pct_change(5) * 100
        df['pct_change_10'] = df['close'].pct_change(10) * 100
        df['pct_change_20'] = df['close'].pct_change(20) * 100
        
        # 2. Price momentum
        df['momentum'] = df['close'] - df['close'].shift(10)
        
        # 3. Volatility (rolling standard deviation)
        df['volatility'] = df['close'].rolling(window=20).std() / df['close'].rolling(window=20).mean()
        
        # 4. High-Low range
        df['hl_range'] = (df['high'] - df['low']) / df['close']
        
        # 5. Position relative to range
        df['close_position'] = (df['close'] - df['low']) / (df['high'] - df['low'])
        
        # 6. Volume change (price action confirmation)
        df['volume_change'] = df['volume'].pct_change(1) * 100
        
        # 7. Price distance from 200-day MA (trend strength)
        df['distance_from_ma200'] = ((df['close'] - df['ma_200']) / df['ma_200']) * 100
        
        logger.info("✓ Price Action features calculated")
        
        # Drop NaN values created by indicators
        original_len = len(df)
        df = df.dropna()
        
        logger.info(f"✓ Features added. {len(df)} rows remaining (dropped {original_len - len(df)} NaN rows)")
        return df
    
    def normalize_features(self, df: pd.DataFrame, feature_columns: List[str]) -> pd.DataFrame:
        """Normalize features to 0-1 range"""
        from sklearn.preprocessing import MinMaxScaler
        
        scaler = MinMaxScaler()
        df[feature_columns] = scaler.fit_transform(df[feature_columns])
        
        return df
    
    def prepare_training_data(self, btc_df: pd.DataFrame, alt_df: pd.DataFrame, 
                            symbol: str) -> pd.DataFrame:
        """
        Prepare training data by combining BTC and altcoin features
        
        Args:
            btc_df: BTC historical data with indicators
            alt_df: Altcoin historical data with indicators
            symbol: Altcoin symbol
            
        Returns:
            Combined dataframe ready for training
        """
        logger.info(f"Preparing training data for {symbol}")
        
        # Ensure both dataframes have the same timestamps
        btc_df = btc_df.set_index('timestamp')
        alt_df = alt_df.set_index('timestamp')
        
        # Rename BTC columns to avoid conflicts
        btc_cols = {col: f'btc_{col}' for col in btc_df.columns if col != 'timestamp'}
        btc_df = btc_df.rename(columns=btc_cols)
        
        # Rename alt columns
        alt_cols = {col: f'alt_{col}' for col in alt_df.columns if col != 'timestamp'}
        alt_df = alt_df.rename(columns=alt_cols)
        
        # Merge on timestamp
        combined_df = btc_df.join(alt_df, how='inner')
        
        # Calculate correlation features
        combined_df['correlation_1min'] = combined_df['btc_close'].rolling(window=60).corr(combined_df['alt_close'])
        combined_df['correlation_5min'] = combined_df['btc_close'].rolling(window=300).corr(combined_df['alt_close'])
        
        # Drop NaN values
        combined_df = combined_df.dropna()
        
        logger.info(f"Training data prepared: {len(combined_df)} rows")
        return combined_df.reset_index()
