"""
Quick test script to verify all modules load correctly
"""
import sys
sys.path.insert(0, '.')

print("Testing module imports...")

try:
    import config
    print("✓ config.py loaded")
    print(f"  - Tracking {len(config.TRACKED_ALTCOINS)} altcoins")
    print(f"  - BTC movement threshold: {config.BTC_MOVEMENT_THRESHOLD}%")
except Exception as e:
    print(f"✗ config.py failed: {e}")

try:
    from stream_manager import StreamManager, HistoricalDataCollector
    print("✓ stream_manager.py loaded")
except Exception as e:
    print(f"✗ stream_manager.py failed: {e}")

try:
    from correlation_analyzer import CorrelationAnalyzer
    print("✓ correlation_analyzer.py loaded")
except Exception as e:
    print(f"✗ correlation_analyzer.py failed: {e}")

try:
    from feature_engineering import FeatureEngineer
    print("✓ feature_engineering.py loaded")
except Exception as e:
    print(f"✗ feature_engineering.py failed: {e}")

try:
    from model_trainer import ModelTrainer
    print("✓ model_trainer.py loaded")
except Exception as e:
    print(f"✗ model_trainer.py failed: {e}")

try:
    from signal_generator import SignalGenerator
    print("✓ signal_generator.py loaded")
except Exception as e:
    print(f"✗ signal_generator.py failed: {e}")

try:
    from api import main
    print("✓ api/main.py loaded")
except Exception as e:
    print(f"✗ api/main.py failed: {e}")

print("\n" + "="*50)
print("Module Test Complete!")
print("="*50)
