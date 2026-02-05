"""
Main FastAPI Application
Centralized server with multiple endpoints for Binance data and model training
"""
from fastapi import FastAPI, HTTPException, Query, WebSocket, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Optional
import logging
import os
from dotenv import load_dotenv

# Import route modules
from routes import binance_routes, training_routes, data_routes

load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Suppress WebSocket connection logs
logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("uvicorn").setLevel(logging.WARNING)

# Create FastAPI app
app = FastAPI(
    title="Crypto Predictions API",
    description="Unified API for Binance data collection and model training",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(binance_routes.router, prefix="/api", tags=["Binance"])
app.include_router(training_routes.router, prefix="/api/training", tags=["Training"])
app.include_router(data_routes.router, prefix="/api/data", tags=["Data"])


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint - API information"""
    return {
        "name": "Crypto Predictions API",
        "version": "2.0.0",
        "status": "running",
        "docs": "/docs",
        "endpoints": {
            "binance": "/api/pairs, /api/pairs/high-volume, /api/chart/{symbol}",
            "training": "/api/training/start, /api/training/status, /api/training/models",
            "data": "/api/data/download, /api/data/list, /api/data/delete"
        }
    }


@app.websocket("/ws/signals")
async def websocket_endpoint(websocket: WebSocket):
    """Dummy WebSocket endpoint - gracefully accepts and closes"""
    await websocket.accept()
    await websocket.close(code=1000, reason="WebSocket not implemented - use REST API")


if __name__ == "__main__":
    import uvicorn
    
    logger.info("🚀 Starting Crypto Predictions API...")
    logger.info("📊 Swagger UI: http://localhost:8000/docs")
    logger.info("📖 ReDoc: http://localhost:8000/redoc")
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="warning",
        access_log=False
    )
