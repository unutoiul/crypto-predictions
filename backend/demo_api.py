"""
Demo mode API - Test the system without trained models
Generates mock signals for testing the UI
"""
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import random
import time
from datetime import datetime
from historical_data_manager import get_data_manager

app = FastAPI(title="Crypto Demo Mode")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DEMO_COINS = ['ETH', 'BNB', 'XRP', 'ADA', 'SOL', 'DOGE', 'AVAX', 'MATIC']

# Global data manager
data_manager = None

@app.on_event("startup")
async def startup_event():
    """Initialize historical data on startup"""
    global data_manager
    data_manager = get_data_manager()
    
    # Download historical data for all coins (24 hours)
    symbols = ['BTC'] + DEMO_COINS
    print(f"Downloading 24h historical data for {len(symbols)} coins...")
    await data_manager.initialize_all_symbols(symbols, hours=24)
    print("Historical data ready!")
    
    # Print stats
    stats = data_manager.get_stats()
    print(f"Cached {stats['total_candles']} candles across {stats['symbols_cached']} symbols")

def generate_mock_signal(symbol: str) -> dict:
    """Generate a realistic-looking mock signal"""
    prob_up = random.uniform(0.1, 0.9)
    prob_down = random.uniform(0.1, 0.9 - prob_up)
    prob_neutral = 1.0 - prob_up - prob_down
    
    fake_prob = random.uniform(0.0, 0.8)
    
    if prob_up > prob_down:
        signal = "BUY"
        breakout_type = "bull_trap" if fake_prob > 0.5 else "genuine"
    elif prob_down > prob_up:
        signal = "SELL"
        breakout_type = "bear_trap" if fake_prob > 0.5 else "genuine"
    else:
        signal = "HOLD"
        breakout_type = "genuine"
    
    confidence = "high" if max(prob_up, prob_down) > 0.7 else "medium" if max(prob_up, prob_down) > 0.5 else "low"
    
    return {
        "symbol": symbol,
        "probability_up": prob_up,
        "probability_down": prob_down,
        "probability_neutral": prob_neutral,
        "fake_breakout_probability": fake_prob,
        "breakout_type": breakout_type,
        "confidence": confidence,
        "expected_movement": f"+{random.uniform(0.1, 2.0):.2f}%" if signal == "BUY" else f"-{random.uniform(0.1, 2.0):.2f}%",
        "signal": signal,
        "current_price": random.uniform(100, 5000),
        "timestamp": time.time()
    }

@app.get("/")
def root():
    return {"status": "Demo Mode Active", "message": "Mock signals for testing"}

@app.get("/api/status")
def get_status():
    return {
        "system_status": "demo_mode",
        "btc_price": random.uniform(40000, 50000),
        "tracked_altcoins": len(DEMO_COINS),
        "active_altcoins": len(DEMO_COINS),
        "altcoins": [{"symbol": s, "price": random.uniform(100, 5000), "active": True} for s in DEMO_COINS]
    }

@app.get("/api/signals/latest")
def get_latest_signals():
    signals = [generate_mock_signal(symbol) for symbol in DEMO_COINS]
    return {"timestamp": datetime.now().isoformat(), "signals": signals}

@app.get("/api/chart/{symbol}")
def get_chart_data(symbol: str, limit: int = 100):
    """Get historical chart data for a symbol"""
    if not data_manager:
        return {"error": "Data manager not initialized"}
    
    candles = data_manager.get_chart_data(symbol.upper(), limit=limit)
    
    return {
        "symbol": symbol,
        "candles": candles,
        "count": len(candles)
    }

@app.get("/api/chart/stats")
def get_chart_stats():
    """Get statistics about cached chart data"""
    if not data_manager:
        return {"error": "Data manager not initialized"}
    
    return data_manager.get_stats()

@app.websocket("/ws/signals")
async def websocket_signals(websocket: WebSocket):
    await websocket.accept()
    print("WebSocket client connected (Demo Mode)")
    
    try:
        await websocket.send_json({
            "type": "connected",
            "message": "Connected to DEMO signal stream (mock data)",
            "tracked_coins": DEMO_COINS
        })
        
        # Send mock signals every 15 seconds
        while True:
            await asyncio.sleep(15)
            
            # Generate mock BTC movement
            btc_price = random.uniform(40000, 50000)
            btc_movement = {
                "pct_change": random.uniform(-1.0, 1.0),
                "direction": "up" if random.random() > 0.5 else "down",
                "timestamp": time.time(),
                "old_price": 45000,
                "new_price": btc_price
            }
            
            # Update BTC in data manager
            if data_manager:
                data_manager.update_with_live_price('BTC', btc_price)
            
            # Generate mock signals
            signals = []
            for symbol in DEMO_COINS:
                signal = generate_mock_signal(symbol)
                signals.append(signal)
                
                # Update price in data manager
                if data_manager:
                    data_manager.update_with_live_price(symbol, signal['current_price'])
            
            await websocket.send_json({
                "type": "signals",
                "btc_movement": btc_movement,
                "signals": signals,
                "timestamp": datetime.now().isoformat()
            })
            
            print(f"Sent mock signals: BTC {btc_movement['pct_change']:.2f}%")
            
    except Exception as e:
        print(f"WebSocket error: {e}")

@app.websocket("/ws/training")
async def websocket_training(websocket: WebSocket):
    """WebSocket endpoint for training progress monitoring"""
    await websocket.accept()
    print("Training monitor WebSocket connected")
    
    try:
        # Send initial status
        await websocket.send_json({
            "type": "status_update",
            "data": {
                "phase": "Demo Mode",
                "progress": 0,
                "current_coin": None,
                "completed_coins": [],
                "models": [],
                "logs": [
                    {"timestamp": "00:00:00", "message": "Demo mode active - Start real training with train_models.py", "level": "info"}
                ]
            }
        })
        
        # Simulate training progress
        coins = ['ETH', 'BNB', 'XRP', 'ADA', 'SOL', 'DOGE', 'AVAX', 'MATIC']
        completed = []
        models = []
        
        for i, coin in enumerate(coins):
            await asyncio.sleep(10)  # 10 seconds per coin in demo
            
            # Start coin
            await websocket.send_json({
                "type": "log",
                "data": {
                    "timestamp": datetime.now().strftime('%H:%M:%S'),
                    "message": f"[DEMO] Starting {coin}...",
                    "level": "info"
                }
            })
            
            await websocket.send_json({
                "type": "status_update",
                "data": {
                    "phase": f"Training {coin}",
                    "progress": int((i / len(coins)) * 100),
                    "current_coin": coin
                }
            })
            
            # Complete coin
            await asyncio.sleep(5)
            acc = random.uniform(0.6, 0.8)
            f1 = random.uniform(0.7, 0.95)
            
            completed.append(coin)
            models.append({
                "symbol": coin,
                "direction_accuracy": acc,
                "fake_breakout_f1": f1
            })
            
            await websocket.send_json({
                "type": "log",
                "data": {
                    "timestamp": datetime.now().strftime('%H:%M:%S'),
                    "message": f"✓ {coin} complete! Accuracy: {acc:.1%}",
                    "level": "success"
                }
            })
            
            await websocket.send_json({
                "type": "status_update",
                "data": {
                    "completed_coins": completed,
                    "models": models,
                    "current_coin": None,
                    "progress": int(((i + 1) / len(coins)) * 100)
                }
            })
        
        # Final status
        await websocket.send_json({
            "type": "status_update",
            "data": {
                "phase": "Complete (Demo)",
                "progress": 100
            }
        })
        
        # Keep connection alive
        while True:
            await asyncio.sleep(30)
            await websocket.send_json({"type": "ping"})
            
    except Exception as e:
        print(f"Training WebSocket error: {e}")

if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print("DEMO MODE - Starting mock API server")
    print("This generates fake signals for UI testing")
    print("=" * 60)
    uvicorn.run(app, host="0.0.0.0", port=8000)
