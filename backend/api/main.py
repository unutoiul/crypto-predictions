"""
FastAPI REST + WebSocket API
Provides endpoints for status, correlations, signals, and real-time WebSocket streaming
"""
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import List, Dict
import asyncio
import json
import logging
from datetime import datetime

from stream_manager import get_stream_manager, StreamManager
from correlation_analyzer import CorrelationAnalyzer
from signal_generator import create_signal_generator, SignalGenerator
from config import API_HOST, API_PORT, CORS_ORIGINS, TRACKED_ALTCOINS, BASE_SYMBOL

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Crypto Correlation System",
    description="Real-time cryptocurrency correlation and signal generation API",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global instances
stream_manager: StreamManager = None
correlation_analyzer: CorrelationAnalyzer = None
signal_generator: SignalGenerator = None
latest_signals: List[Dict] = []
active_websockets: List[WebSocket] = []


@app.on_event("startup")
async def startup_event():
    """Initialize system on startup"""
    global stream_manager, correlation_analyzer, signal_generator
    
    logger.info("Starting Crypto Correlation System...")
    
    # Initialize stream manager
    stream_manager = get_stream_manager()
    
    # Initialize correlation analyzer
    correlation_analyzer = CorrelationAnalyzer(stream_manager)
    
    # Initialize signal generator
    signal_generator = create_signal_generator(stream_manager)
    
    # Register BTC movement callback
    stream_manager.register_btc_movement_callback(on_btc_movement)
    
    # Start WebSocket streaming in background
    asyncio.create_task(stream_manager.start())
    
    logger.info("System started successfully")


async def on_btc_movement(btc_movement_data: Dict):
    """Callback when BTC moves significantly"""
    global latest_signals, active_websockets
    
    logger.info(f"BTC Movement callback triggered: {btc_movement_data['pct_change']:.2f}%")
    
    # Generate signals
    signals = await signal_generator.generate_signals(btc_movement_data)
    latest_signals = signals
    
    # Broadcast to all connected WebSocket clients
    if active_websockets:
        message = {
            'type': 'signals',
            'btc_movement': btc_movement_data,
            'signals': signals,
            'timestamp': datetime.now().isoformat()
        }
        
        # Send to all connected clients
        disconnected = []
        for websocket in active_websockets:
            try:
                await websocket.send_json(message)
            except Exception as e:
                logger.error(f"Error sending to WebSocket: {e}")
                disconnected.append(websocket)
        
        # Remove disconnected clients
        for ws in disconnected:
            active_websockets.remove(ws)


# REST Endpoints

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "name": "Crypto Correlation System",
        "status": "running",
        "version": "1.0.0"
    }


@app.get("/api/coins")
async def get_tracked_coins_endpoint():
    """Return list of tracked altcoins via service layer."""
    return {"coins": fetch_tracked_coins()}

    """Get system status and active coins"""
    btc_price = stream_manager.get_latest_price(BASE_SYMBOL) if stream_manager else None
    
    altcoin_status = []
    for symbol in TRACKED_ALTCOINS:
        price = stream_manager.get_latest_price(symbol) if stream_manager else None
        altcoin_status.append({
            'symbol': symbol,
            'price': price,
            'active': price is not None
        })
    
    return {
        'system_status': 'running',
        'btc_price': btc_price,
        'tracked_altcoins': len(TRACKED_ALTCOINS),
        'active_altcoins': sum(1 for s in altcoin_status if s['active']),
        'altcoins': altcoin_status,
        'connected_clients': len(active_websockets)
    }


@app.get("/api/correlations/current")
async def get_current_correlations():
    """Get current correlation coefficients for all altcoins"""
    if not correlation_analyzer:
        return JSONResponse(status_code=503, content={"error": "System not ready"})
    
    correlations = correlation_analyzer.get_all_correlations()
    
    # Format for frontend
    result = []
    for symbol, corr_dict in correlations.items():
        result.append({
            'symbol': symbol,
            'correlations': corr_dict,
            'price': stream_manager.get_latest_price(symbol)
        })
    
    return {
        'timestamp': datetime.now().isoformat(),
        'data': result
    }


@app.get("/api/signals/latest")
async def get_latest_signals():
    """Get latest signals for all coins"""
    return {
        'timestamp': datetime.now().isoformat(),
        'signals': latest_signals
    }


@app.get("/api/model/performance")
async def get_model_performance():
    """Get model accuracy metrics per coin"""
    # This would return cached metrics from training
    # For now, return placeholder
    return {
        'message': 'Model performance metrics available after training',
        'tracked_coins': TRACKED_ALTCOINS
    }


@app.get("/api/prices/current")
async def get_current_prices():
    """Get current prices for all tracked coins"""
    prices = {
        'BTC': stream_manager.get_latest_price(BASE_SYMBOL)
    }
    
    for symbol in TRACKED_ALTCOINS:
        prices[symbol] = stream_manager.get_latest_price(symbol)
    
    return {
        'timestamp': datetime.now().isoformat(),
        'prices': prices
    }


# WebSocket Endpoints

@app.websocket("/ws/signals")
async def websocket_signals(websocket: WebSocket):
    """
    Main WebSocket endpoint for real-time signal streaming
    Emits signal events whenever BTC moves
    """
    await websocket.accept()
    active_websockets.append(websocket)
    logger.info(f"WebSocket client connected. Total clients: {len(active_websockets)}")
    
    try:
        # Send initial connection message
        await websocket.send_json({
            'type': 'connected',
            'message': 'Connected to signal stream',
            'tracked_coins': TRACKED_ALTCOINS
        })
        
        # Keep connection alive and handle incoming messages
        while True:
            try:
                # Wait for messages from client (e.g., ping)
                data = await websocket.receive_text()
                
                # Echo back (for ping/pong)
                if data == 'ping':
                    await websocket.send_json({'type': 'pong'})
                    
            except WebSocketDisconnect:
                break
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
                break
                
    finally:
        if websocket in active_websockets:
            active_websockets.remove(websocket)
        logger.info(f"WebSocket client disconnected. Remaining clients: {len(active_websockets)}")


@app.websocket("/ws/prices")
async def websocket_prices(websocket: WebSocket):
    """
    WebSocket endpoint for raw price stream (for charts)
    """
    await websocket.accept()
    logger.info("Price stream WebSocket client connected")
    
    try:
        while True:
            # Send current prices every second
            prices = {
                'BTC': stream_manager.get_latest_price(BASE_SYMBOL)
            }
            
            for symbol in TRACKED_ALTCOINS:
                prices[symbol] = stream_manager.get_latest_price(symbol)
            
            await websocket.send_json({
                'type': 'prices',
                'data': prices,
                'timestamp': datetime.now().isoformat()
            })
            
            await asyncio.sleep(1)
            
    except WebSocketDisconnect:
        logger.info("Price stream WebSocket client disconnected")
    except Exception as e:
        logger.error(f"Price stream WebSocket error: {e}")


if __name__ == "__main__":
    import uvicorn
    
    logger.info(f"Starting API server on {API_HOST}:{API_PORT}")
    uvicorn.run(
        "main:app",
        host=API_HOST,
        port=API_PORT,
        reload=False,
        log_level="info"
    )
