"""
Real-time signal generation engine
Generates trading signals when BTC moves, with <200ms latency
"""
import numpy as np
import logging
from typing import Dict, List
import time

from stream_manager import StreamManager
from correlation_analyzer import CorrelationAnalyzer
from model_trainer import ModelTrainer
from config import (
    TRACKED_ALTCOINS, CONFIDENCE_THRESHOLDS, 
    FAKE_BREAKOUT_THRESHOLDS, MODEL_TYPE
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SignalGenerator:
    """Generate real-time trading signals for all altcoins"""
    
    def __init__(self, stream_manager: StreamManager, correlation_analyzer: CorrelationAnalyzer):
        self.stream_manager = stream_manager
        self.correlation_analyzer = correlation_analyzer
        self.model_trainer = ModelTrainer(MODEL_TYPE)
        
        # Load all models into memory for fast inference
        self.direction_models = {}
        self.fake_breakout_models = {}
        
        self._load_models()
    
    def _load_models(self):
        """Load all trained models into memory"""
        logger.info("Loading models for all altcoins...")
        
        for symbol in TRACKED_ALTCOINS:
            try:
                dir_model = self.model_trainer.load_model(symbol, 'direction')
                fake_model = self.model_trainer.load_model(symbol, 'fake_breakout')
                
                self.direction_models[symbol] = dir_model
                self.fake_breakout_models[symbol] = fake_model
                
                logger.info(f"Loaded models for {symbol}")
            except FileNotFoundError:
                logger.warning(f"Models not found for {symbol}. Train models first.")
        
        logger.info(f"Loaded {len(self.direction_models)} direction models and {len(self.fake_breakout_models)} fake breakout models")
    
    def predict_single_coin(self, symbol: str, features: Dict) -> Dict:
        """
        Predict for a single altcoin
        
        Args:
            symbol: Altcoin symbol
            features: Feature dictionary from CorrelationAnalyzer
            
        Returns:
            Signal dictionary with predictions
        """
        if symbol not in self.direction_models:
            logger.warning(f"No model for {symbol}")
            return None
        
        try:
            # Convert features to array (need to match training feature order)
            # For now, use a simplified version with key features
            feature_values = [
                features.get('corr_60s', 0),
                features.get('corr_300s', 0),
                features.get('corr_900s', 0),
                features.get('btc_pct_change', 0),
                features.get('btc_direction', 0),
                features.get('alt_volatility', 0),
                features.get('has_breakout', 0),
                features.get('volume_proxy', 0)
            ]
            
            X = np.array([feature_values])
            
            # Predict direction (probabilities for UP/DOWN/NEUTRAL)
            dir_model = self.direction_models[symbol]
            dir_probs = dir_model.predict_proba(X)[0]
            
            # Map probabilities: [DOWN, NEUTRAL, UP]
            prob_down = dir_probs[0]
            prob_neutral = dir_probs[1]
            prob_up = dir_probs[2]
            
            # Predict fake breakout probability
            fake_model = self.fake_breakout_models[symbol]
            fake_prob = fake_model.predict_proba(X)[0][1]  # Probability of class 1 (fake)
            
            # Determine signal
            if prob_up > 0.5:
                signal = 'BUY'
            elif prob_down > 0.5:
                signal = 'SELL'
            else:
                signal = 'HOLD'
            
            # Determine confidence
            max_prob = max(prob_up, prob_down, prob_neutral)
            if max_prob >= CONFIDENCE_THRESHOLDS['high']:
                confidence = 'high'
            elif max_prob >= CONFIDENCE_THRESHOLDS['medium']:
                confidence = 'medium'
            else:
                confidence = 'low'
            
            # Determine breakout type
            if fake_prob > 0.5:
                if signal == 'BUY':
                    breakout_type = 'bull_trap'
                elif signal == 'SELL':
                    breakout_type = 'bear_trap'
                else:
                    breakout_type = 'genuine'
            else:
                breakout_type = 'genuine'
            
            # Expected movement (simplified estimate)
            expected_pct = features.get('btc_pct_change', 0) * prob_up if signal == 'BUY' else features.get('btc_pct_change', 0) * prob_down
            expected_movement = f"+{expected_pct:.2f}%" if expected_pct > 0 else f"{expected_pct:.2f}%"
            
            # Build signal
            result = {
                'symbol': symbol,
                'probability_up': float(prob_up),
                'probability_down': float(prob_down),
                'probability_neutral': float(prob_neutral),
                'fake_breakout_probability': float(fake_prob),
                'breakout_type': breakout_type,
                'confidence': confidence,
                'expected_movement': expected_movement,
                'signal': signal,
                'current_price': self.stream_manager.get_latest_price(symbol),
                'timestamp': time.time()
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Error predicting for {symbol}: {e}")
            return None
    
    async def generate_signals(self, btc_movement_data: Dict) -> List[Dict]:
        """
        Generate signals for all altcoins when BTC moves
        This is the main function called when BTC movement is detected
        
        Args:
            btc_movement_data: BTC movement information
            
        Returns:
            List of signal dictionaries for all altcoins
        """
        start_time = time.time()
        logger.info(f"Generating signals for BTC movement: {btc_movement_data['pct_change']:.2f}%")
        
        signals = []
        
        # Process all altcoins
        for symbol in TRACKED_ALTCOINS:
            try:
                # Extract features (<50ms target)
                features = self.correlation_analyzer.extract_realtime_features(symbol, btc_movement_data)
                
                # Predict (<10ms target per coin)
                signal = self.predict_single_coin(symbol, features)
                
                if signal:
                    signals.append(signal)
                    
            except Exception as e:
                logger.error(f"Error generating signal for {symbol}: {e}")
        
        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"Generated {len(signals)} signals in {elapsed_ms:.2f}ms")
        
        # Log performance warning if > 200ms
        if elapsed_ms > 200:
            logger.warning(f"Signal generation took {elapsed_ms:.2f}ms (target: <200ms)")
        
        return signals
    
    def get_latest_signals(self) -> List[Dict]:
        """Get the most recent signals (for REST API)"""
        # This would typically cache the last generated signals
        # For now, return empty list (signals are generated on BTC movement)
        return []


def create_signal_generator(stream_manager: StreamManager) -> SignalGenerator:
    """Factory function to create SignalGenerator"""
    correlation_analyzer = CorrelationAnalyzer(stream_manager)
    return SignalGenerator(stream_manager, correlation_analyzer)
