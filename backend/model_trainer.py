"""
ML Model Training Pipeline
Trains lightweight models (Random Forest/XGBoost) for each altcoin
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.metrics import classification_report, accuracy_score, f1_score
import xgboost as xgb
import joblib
import os
import logging
from typing import Dict, Tuple

from config import MODEL_TYPE, MODEL_DIR, TRACKED_ALTCOINS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ModelTrainer:
    """Train ML models for altcoin direction and fake breakout prediction"""
    
    def __init__(self, model_type: str = MODEL_TYPE):
        self.model_type = model_type
        os.makedirs(MODEL_DIR, exist_ok=True)
        logger.info(f"ModelTrainer initialized with model type: {model_type}")
    
    def create_labels(self, df: pd.DataFrame, future_window: int = 10) -> pd.DataFrame:
        """
        Create target labels for training
        
        Args:
            df: DataFrame with price data
            future_window: Number of periods to look ahead (default 10 = 10 minutes)
            
        Returns:
            DataFrame with labels added
        """
        logger.info(f"Creating labels with {future_window} period lookahead")
        
        # Calculate future price change
        df['future_price'] = df['alt_close'].shift(-future_window)
        df['future_pct_change'] = ((df['future_price'] - df['alt_close']) / df['alt_close']) * 100
        
        # Create direction labels: UP (1), DOWN (-1), NEUTRAL (0)
        def classify_direction(pct_change):
            if pd.isna(pct_change):
                return None
            elif pct_change > 0.2:  # >0.2% = UP
                return 1
            elif pct_change < -0.2:  # <-0.2% = DOWN
                return -1
            else:  # -0.2% to 0.2% = NEUTRAL
                return 0
        
        df['direction_label'] = df['future_pct_change'].apply(classify_direction)
        
        # Create fake breakout labels
        # A movement is a "fake breakout" if it reverses within 1-5 minutes
        df['price_1min_later'] = df['alt_close'].shift(-1)
        df['price_5min_later'] = df['alt_close'].shift(-5)
        
        def is_fake_breakout(row):
            if pd.isna(row['future_pct_change']):
                return None
            
            # If price moved up but reversed within 5 min
            if row['future_pct_change'] > 0.3:
                reversal = ((row['price_5min_later'] - row['alt_close']) / row['alt_close']) * 100
                if reversal < -0.2:  # Reversed down
                    return 1  # Fake breakout (bull trap)
            
            # If price moved down but reversed within 5 min
            elif row['future_pct_change'] < -0.3:
                reversal = ((row['price_5min_later'] - row['alt_close']) / row['alt_close']) * 100
                if reversal > 0.2:  # Reversed up
                    return 1  # Fake breakout (bear trap)
            
            return 0  # Genuine movement
        
        df['fake_breakout_label'] = df.apply(is_fake_breakout, axis=1)
        
        # Drop rows with NaN labels
        df = df.dropna(subset=['direction_label', 'fake_breakout_label'])
        
        logger.info(f"Labels created. {len(df)} rows remaining")
        return df
    
    def prepare_features_and_labels(self, df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Prepare feature matrix and label vectors
        
        Returns:
            X: Feature matrix
            y_direction: Direction labels
            y_fake: Fake breakout labels
        """
        # Select feature columns (exclude labels and metadata)
        exclude_cols = [
            'timestamp', 'direction_label', 'fake_breakout_label',
            'future_price', 'future_pct_change', 'price_1min_later', 'price_5min_later'
        ]
        
        feature_cols = [col for col in df.columns if col not in exclude_cols]
        
        X = df[feature_cols].values
        y_direction = df['direction_label'].values
        y_fake = df['fake_breakout_label'].values
        
        logger.info(f"Prepared {X.shape[0]} samples with {X.shape[1]} features")
        return X, y_direction, y_fake
    
    def train_direction_model(self, X_train: np.ndarray, y_train: np.ndarray) -> object:
        """Train model to predict direction (UP/DOWN/NEUTRAL)"""
        logger.info(f"Training direction model ({self.model_type})")
        
        if self.model_type == 'xgboost':
            model = xgb.XGBClassifier(
                n_estimators=100,
                max_depth=6,
                learning_rate=0.1,
                objective='multi:softprob',
                num_class=3,
                random_state=42
            )
        elif self.model_type == 'random_forest':
            model = RandomForestClassifier(
                n_estimators=100,
                max_depth=10,
                random_state=42,
                n_jobs=-1
            )
        else:
            raise ValueError(f"Unknown model type: {self.model_type}")
        
        # Convert labels to 0, 1, 2 for multi-class classification
        y_train_mapped = y_train + 1  # -1 -> 0, 0 -> 1, 1 -> 2
        
        model.fit(X_train, y_train_mapped)
        logger.info("Direction model training complete")
        
        return model
    
    def train_fake_breakout_model(self, X_train: np.ndarray, y_train: np.ndarray) -> object:
        """Train model to predict fake breakouts (binary classification)"""
        logger.info(f"Training fake breakout model ({self.model_type})")
        
        if self.model_type == 'xgboost':
            model = xgb.XGBClassifier(
                n_estimators=100,
                max_depth=5,
                learning_rate=0.1,
                objective='binary:logistic',
                random_state=42
            )
        elif self.model_type == 'random_forest':
            model = RandomForestClassifier(
                n_estimators=100,
                max_depth=8,
                random_state=42,
                n_jobs=-1
            )
        else:
            raise ValueError(f"Unknown model type: {self.model_type}")
        
        model.fit(X_train, y_train)
        logger.info("Fake breakout model training complete")
        
        return model
    
    def evaluate_model(self, model: object, X_test: np.ndarray, y_test: np.ndarray, 
                      model_name: str) -> Dict:
        """Evaluate model performance"""
        logger.info(f"Evaluating {model_name}")
        
        y_pred = model.predict(X_test)
        
        accuracy = accuracy_score(y_test, y_pred)
        
        # Get classification report
        report = classification_report(y_test, y_pred, output_dict=True, zero_division=0)
        
        metrics = {
            'accuracy': accuracy,
            'precision': report['weighted avg']['precision'],
            'recall': report['weighted avg']['recall'],
            'f1_score': report['weighted avg']['f1-score'],
            'report': report
        }
        
        logger.info(f"{model_name} - Accuracy: {accuracy:.4f}, F1: {metrics['f1_score']:.4f}")
        
        return metrics
    
    def train_and_save_models(self, symbol: str, training_df: pd.DataFrame) -> Dict:
        """
        Train both models for a symbol and save them
        
        Args:
            symbol: Altcoin symbol
            training_df: Prepared training data with features
            
        Returns:
            Dictionary with evaluation metrics
        """
        logger.info(f"Training models for {symbol}")
        
        # Create labels
        df_with_labels = self.create_labels(training_df)
        
        # Prepare features and labels
        X, y_direction, y_fake = self.prepare_features_and_labels(df_with_labels)
        
        # Train-test split (70-30)
        X_train, X_test, y_dir_train, y_dir_test, y_fake_train, y_fake_test = train_test_split(
            X, y_direction, y_fake, test_size=0.3, random_state=42, stratify=y_direction
        )
        
        # Train direction model
        direction_model = self.train_direction_model(X_train, y_dir_train)
        dir_metrics = self.evaluate_model(direction_model, X_test, y_dir_test, f"{symbol}_direction")
        
        # Train fake breakout model
        fake_model = self.train_fake_breakout_model(X_train, y_fake_train)
        fake_metrics = self.evaluate_model(fake_model, X_test, y_fake_test, f"{symbol}_fake_breakout")
        
        # Save models
        dir_model_path = os.path.join(MODEL_DIR, f"{symbol}_direction.pkl")
        fake_model_path = os.path.join(MODEL_DIR, f"{symbol}_fake_breakout.pkl")
        
        joblib.dump(direction_model, dir_model_path)
        joblib.dump(fake_model, fake_model_path)
        
        logger.info(f"Models saved for {symbol}")
        
        # Return combined metrics
        metrics = {
            'symbol': symbol,
            'direction_metrics': dir_metrics,
            'fake_breakout_metrics': fake_metrics,
            'training_samples': len(X),
            'model_paths': {
                'direction': dir_model_path,
                'fake_breakout': fake_model_path
            }
        }
        
        return metrics
    
    def load_model(self, symbol: str, model_name: str) -> object:
        """Load a trained model"""
        model_path = os.path.join(MODEL_DIR, f"{symbol}_{model_name}.pkl")
        
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Model not found: {model_path}")
        
        model = joblib.load(model_path)
        logger.info(f"Loaded model: {model_path}")
        
        return model
