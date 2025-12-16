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

app = FastAPI(title="Crypto Demo Mode")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DEMO_COINS = ['ETH', 'BNB', 'XRP', 'ADA', 'SOL', 'DOGE', 'AVAX', 'MATIC']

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
            btc_movement = {
                "pct_change": random.uniform(-1.0, 1.0),
                "direction": "up" if random.random() > 0.5 else "down",
                "timestamp": time.time(),
                "old_price": 45000,
                "new_price": 45000 * (1 + random.uniform(-0.01, 0.01))
            }
            
            # Generate mock signals
            signals = [generate_mock_signal(symbol) for symbol in DEMO_COINS]
            
            await websocket.send_json({
                "type": "signals",
                "btc_movement": btc_movement,
                "signals": signals,
                "timestamp": datetime.now().isoformat()
            })
            
            print(f"Sent mock signals: BTC {btc_movement['pct_change']:.2f}%")
            
    except Exception as e:
        print(f"WebSocket error: {e}")

if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print("DEMO MODE - Starting mock API server")
    print("This generates fake signals for UI testing")
    print("=" * 60)
    uvicorn.run(app, host="0.0.0.0", port=8000)
