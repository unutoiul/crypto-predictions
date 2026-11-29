"""
Main FastAPI Application
Centralized server: Binance market data, data downloads, and the research engine
(lead-lag analysis, training, backtests, reports).

Run with:  python main.py        (from the backend folder, virtual environment active)
"""
import logging
from datetime import datetime, timezone

import settings  # must come first: loads .env before the route modules read their settings

from fastapi import FastAPI, Response, WebSocket
from fastapi.middleware.cors import CORSMiddleware

import auth
from crypto_compare import __version__ as ENGINE_VERSION
from routes import (binance_routes, data_routes, desk_routes, market_routes, pipeline_routes, research_routes,
                    training_routes)

# Configure logging
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger(__name__)

# Suppress WebSocket connection logs
logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("uvicorn").setLevel(logging.WARNING)

API_VERSION = "3.0.0"

# Create FastAPI app
app = FastAPI(
    title="Crypto Predictions API",
    description="Binance data collection plus the Crypto Currency Compare research engine "
                "(BTC -> altcoin lead-lag analysis, model training, backtesting).",
    version=API_VERSION,
    docs_url="/docs",
    redoc_url="/redoc"
)

# Login (only enforced when APP_PASSWORD is set). Added before CORS so that CORS wraps it
# and the browser can read the 401 responses.
auth.check_configuration()
app.middleware("http")(auth.require_login)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Auth"])
app.include_router(binance_routes.router, prefix="/api", tags=["Binance"])
app.include_router(market_routes.router, prefix="/api/market", tags=["Market"])
app.include_router(training_routes.router, prefix="/api/training", tags=["Training"])
app.include_router(data_routes.router, prefix="/api/data", tags=["Data"])
app.include_router(research_routes.router, prefix="/api/research", tags=["Research"])
app.include_router(desk_routes.router, prefix="/api/desk", tags=["Desk"])
app.include_router(pipeline_routes.router, prefix="/api/pipeline", tags=["Pipeline"])


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint - API information"""
    return {
        "name": "Crypto Predictions API",
        "version": API_VERSION,
        "status": "running",
        "docs": "/docs",
        "endpoints": {
            "health": "/api/health",
            "binance": "/api/pairs, /api/pairs/high-volume, /api/pairs/{symbol}, /api/chart/{symbol}",
            "market": "/api/market/universe, /api/market/scan",
            "pipeline": "/api/pipeline/options, /api/pipeline/analyses, /api/pipeline/trainings, "
                        "/api/pipeline/strategies, /api/pipeline/live",
            "desk": "/api/desk/forecast, /api/desk/train, /api/desk/backdrop, /api/desk/events",
            "data": "/api/data/download, /api/data/list, /api/data/correlations, /api/data/delete",
            "research": "/api/research/regimes, /api/research/download, /api/research/analyze, "
                        "/api/research/backtest, /api/research/jobs, /api/research/runs, "
                        "/api/research/signals/live",
            "training": "/api/training/start, /api/training/status, /api/training/models",
        }
    }


@app.get("/api/health", tags=["Root"])
async def health():
    """Liveness check used by the web app's connection indicator."""
    return {
        "status": "ok",
        "api_version": API_VERSION,
        "engine_version": ENGINE_VERSION,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "active_jobs": len(research_routes.jobs.active()),
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """No icon: answer quietly so browsers opening a report do not log a 404."""
    return Response(status_code=204)


@app.websocket("/ws/signals")
async def websocket_endpoint(websocket: WebSocket):
    """Dummy WebSocket endpoint - gracefully accepts and closes"""
    await websocket.accept()
    await websocket.close(code=1000, reason="WebSocket not implemented - use REST API")


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Crypto Predictions API on port %s", settings.API_PORT)
    logger.info("Swagger UI: http://localhost:%s/docs", settings.API_PORT)

    uvicorn.run(
        app,
        host=settings.API_HOST,
        port=settings.API_PORT,
        log_level="warning",
        access_log=False
    )
