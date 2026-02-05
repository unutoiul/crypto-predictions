"""
Binance Pairs API with Swagger Documentation
Simple FastAPI server for monitoring Binance trading pairs
"""
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, Path
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Optional
import requests
from datetime import datetime
import logging
import os
from dotenv import load_dotenv

load_dotenv()

# Configure logging - suppress noisy logs
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Suppress WebSocket connection logs
logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("uvicorn").setLevel(logging.WARNING)

# Create FastAPI app with metadata for Swagger
app = FastAPI(
    title="Binance Trading Pairs Monitor API",
    description="Real-time monitoring of Binance USDT trading pairs with data download capabilities",
    version="1.0.0",
    docs_url="/docs",  # Swagger UI
    redoc_url="/redoc"  # ReDoc alternative documentation
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BINANCE_API_BASE = os.getenv("BINANCE_API_BASE", "https://api.binance.com/api/v3")


@app.get("/", tags=["Root"])
async def root():
    """
    Root endpoint - API information
    """
    return {
        "name": "Binance Trading Pairs Monitor API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
        "endpoints": {
            "pairs": "/api/pairs",
            "pair_details": "/api/pairs/{symbol}",
            "high_volume": "/api/pairs/high-volume",
            "download_data": "/api/data/download/{symbol}"
        }
    }


@app.get("/api/pairs", tags=["Trading Pairs"])
async def get_all_pairs():
    """
    Get all available USDT trading pairs from Binance
    
    Returns:
    - List of all active USDT pairs
    - Separated into BTC and altcoins
    - Total counts
    """
    try:
        response = requests.get(f"{BINANCE_API_BASE}/exchangeInfo", timeout=10)
        response.raise_for_status()
        data = response.json()
        
        # Filter for USDT pairs that are actively trading
        usdt_pairs = []
        for symbol_info in data['symbols']:
            if (symbol_info['quoteAsset'] == 'USDT' and 
                symbol_info['status'] == 'TRADING'):
                base_asset = symbol_info['baseAsset']
                usdt_pairs.append({
                    'symbol': base_asset,
                    'pair': f'{base_asset}/USDT',
                    'binance_symbol': f'{base_asset}USDT',
                    'status': symbol_info['status']
                })
        
        # Sort alphabetically
        usdt_pairs.sort(key=lambda x: x['symbol'])
        
        # Separate BTC and altcoins
        btc_pair = next((p for p in usdt_pairs if p['symbol'] == 'BTC'), None)
        alt_pairs = [p for p in usdt_pairs if p['symbol'] != 'BTC']
        
        return {
            'timestamp': datetime.now().isoformat(),
            'total_count': len(usdt_pairs),
            'btc_pair': btc_pair,
            'altcoins': alt_pairs,
            'altcoin_count': len(alt_pairs)
        }
        
    except Exception as e:
        logger.error(f"Error fetching pairs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/pairs/high-volume", tags=["Trading Pairs"])
async def get_high_volume_pairs(
    min_volume: float = Query(1000000, description="Minimum 24h volume in USDT"),
    limit: int = Query(50, description="Maximum number of pairs to return", le=200)
):
    """
    Get trading pairs filtered by minimum 24h volume
    
    Parameters:
    - min_volume: Minimum 24h quote volume in USDT (default: 1,000,000)
    - limit: Maximum number of results to return (default: 50, max: 200)
    
    Returns pairs sorted by volume (highest first)
    """
    try:
        response = requests.get(f"{BINANCE_API_BASE}/ticker/24hr", timeout=10)
        response.raise_for_status()
        tickers = response.json()
        
        # Filter USDT pairs with sufficient volume (exclude stablecoins and wrapped assets)
        excluded_symbols = {
            # Stablecoins
            'USDC', 'BUSD', 'TUSD', 'USDP', 'DAI', 'FDUSD', 'USD1', 'USDD', 'GUSD', 'USDJ', 'UST', 'USTC', 'USDS',
            'FRAX', 'LUSD', 'SUSD', 'CUSD', 'EURC', 'EURT', 'EUR', 'GBP', 'AUD', 'BRL', 'BIDR', 'IDRT',
            # Wrapped/pegged assets
            'WBTC', 'WETH', 'BTCB', 'WBNB', 'STETH', 'CBETH', 'RETH',
            # Exchange tokens that are often considered "not altcoins"
            'BFUSD', 'PAXG', 'XAUT'
        }
        high_volume_pairs = []
        for ticker in tickers:
            if ticker['symbol'].endswith('USDT'):
                base_asset = ticker['symbol'][:-4]  # Remove 'USDT'
                if base_asset in excluded_symbols:
                    continue
                quote_volume = float(ticker['quoteVolume'])
                if quote_volume >= min_volume:
                    base_asset = ticker['symbol'][:-4]  # Remove 'USDT'
                    high_volume_pairs.append({
                        'symbol': base_asset,
                        'pair': f'{base_asset}/USDT',
                        'binance_symbol': ticker['symbol'],
                        'price': float(ticker['lastPrice']),
                        'price_change_percent_24h': float(ticker['priceChangePercent']),
                        'volume_24h': float(ticker['volume']),
                        'quote_volume_24h_usdt': quote_volume,
                        'trades_24h': int(ticker['count'])
                    })
        
        # Sort by volume (highest first)
        high_volume_pairs.sort(key=lambda x: x['quote_volume_24h_usdt'], reverse=True)
        
        # Limit results
        high_volume_pairs = high_volume_pairs[:limit]
        
        return {
            'timestamp': datetime.now().isoformat(),
            'min_volume_filter': min_volume,
            'total_pairs': len(high_volume_pairs),
            'pairs': high_volume_pairs
        }
        
    except Exception as e:
        logger.error(f"Error filtering by volume: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/pairs/{symbol}", tags=["Trading Pairs"])
async def get_pair_details(symbol: str = Path(..., pattern=r"^[A-Za-z0-9]+$", description="Base asset symbol (e.g., BTC, ETH, SOL)")):
    """
    Get detailed information about a specific trading pair
    
    Parameters:
    - symbol: Base asset symbol (e.g., BTC, ETH, SOL)
    
    Returns detailed 24h statistics including:
    - Current price
    - 24h price change percentage
    - 24h volume
    - High/Low prices
    - Number of trades
    """
    try:
        ticker_response = requests.get(
            f"{BINANCE_API_BASE}/ticker/24hr",
            params={'symbol': f'{symbol.upper()}USDT'},
            timeout=10
        )
        ticker_response.raise_for_status()
        ticker = ticker_response.json()
        
        return {
            'symbol': symbol.upper(),
            'pair': f'{symbol.upper()}/USDT',
            'binance_symbol': f'{symbol.upper()}USDT',
            'price': float(ticker['lastPrice']),
            'price_change_24h': float(ticker['priceChange']),
            'price_change_percent_24h': float(ticker['priceChangePercent']),
            'volume_24h': float(ticker['volume']),
            'quote_volume_24h_usdt': float(ticker['quoteVolume']),
            'high_24h': float(ticker['highPrice']),
            'low_24h': float(ticker['lowPrice']),
            'trades_24h': int(ticker['count']),
            'timestamp': datetime.now().isoformat()
        }
        
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 400:
            raise HTTPException(status_code=404, detail=f"Pair {symbol}/USDT not found")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.error(f"Error fetching pair details: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/data/download/{symbol}", tags=["Data Download"])
async def download_historical_data(
    symbol: str,
    interval: str = Query("1m", description="Kline interval: 1m, 5m, 15m, 1h, 1d, etc."),
    limit: int = Query(100, description="Number of candles to fetch (max 1000)", le=1000)
):
    """
    Download historical OHLCV data for a trading pair
    
    Parameters:
    - symbol: Base asset symbol (e.g., BTC, ETH, SOL)
    - interval: Candlestick interval (1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w)
    - limit: Number of candles to return (default: 100, max: 1000)
    
    Returns:
    - OHLCV candlestick data
    - Each candle includes: timestamp, open, high, low, close, volume
    """
    try:
        # Validate interval
        valid_intervals = ['1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '8h', '12h', '1d', '3d', '1w', '1M']
        if interval not in valid_intervals:
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid interval. Must be one of: {', '.join(valid_intervals)}"
            )
        
        # Fetch klines from Binance
        klines_response = requests.get(
            f"{BINANCE_API_BASE}/klines",
            params={
                'symbol': f'{symbol.upper()}USDT',
                'interval': interval,
                'limit': limit
            },
            timeout=10
        )
        klines_response.raise_for_status()
        klines = klines_response.json()
        
        # Convert to OHLCV format
        candles = []
        for kline in klines:
            candles.append({
                'timestamp': int(kline[0]),  # Open time in ms
                'datetime': datetime.fromtimestamp(int(kline[0]) / 1000).isoformat(),
                'open': float(kline[1]),
                'high': float(kline[2]),
                'low': float(kline[3]),
                'close': float(kline[4]),
                'volume': float(kline[5]),
                'close_time': int(kline[6]),
                'quote_volume': float(kline[7]),
                'trades': int(kline[8])
            })
        
        return {
            'symbol': symbol.upper(),
            'pair': f'{symbol.upper()}/USDT',
            'interval': interval,
            'candles': candles,
            'count': len(candles),
            'timestamp': datetime.now().isoformat()
        }
        
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 400:
            raise HTTPException(status_code=404, detail=f"Pair {symbol}/USDT not found or invalid parameters")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.error(f"Error downloading data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/chart/{symbol}", tags=["Chart Data"])
async def get_chart_data(
    symbol: str,
    limit: int = Query(100, description="Number of candles to return (default: 100, max: 1000)")
):
    """
    Get chart data (OHLCV candles) for a specific symbol.
    
    This endpoint is optimized for displaying charts in the frontend.
    Uses 1-minute candles by default.
    
    **Parameters:**
    - **symbol**: Trading pair symbol (e.g., 'BTC', 'ETH') - will be converted to {SYMBOL}USDT
    - **limit**: Number of candles to return (default: 100, max: 1000)
    
    **Returns:**
    - Symbol information
    - Array of OHLCV candles with timestamps
    - Count of candles returned
    
    **Example:** `/api/chart/BTC?limit=100`
    """
    try:
        # Fetch klines (candlestick) data
        klines_response = requests.get(
            f'{BINANCE_API_BASE}/klines',
            params={
                'symbol': f'{symbol.upper()}USDT',
                'interval': '1m',  # 1-minute candles for charts
                'limit': min(limit, 1000)  # Cap at 1000
            },
            timeout=10
        )
        klines_response.raise_for_status()
        klines = klines_response.json()
        
        # Convert to OHLCV format
        candles = []
        for kline in klines:
            candles.append({
                'timestamp': int(kline[0]),  # Open time in ms
                'datetime': datetime.fromtimestamp(int(kline[0]) / 1000).isoformat(),
                'open': float(kline[1]),
                'high': float(kline[2]),
                'low': float(kline[3]),
                'close': float(kline[4]),
                'volume': float(kline[5]),
                'close_time': int(kline[6]),
                'quote_volume': float(kline[7]),
                'trades': int(kline[8])
            })
        
        logger.info(f"Chart data requested: {symbol.upper()}/USDT - {len(candles)} candles")
        
        return {
            'symbol': symbol.upper(),
            'pair': f'{symbol.upper()}/USDT',
            'interval': '1m',
            'candles': candles,
            'count': len(candles),
            'timestamp': datetime.now().isoformat()
        }
        
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 400:
            raise HTTPException(status_code=404, detail=f"Pair {symbol}/USDT not found")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.error(f"Error fetching chart data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/signals")
async def websocket_endpoint(websocket: WebSocket):
    """
    Dummy WebSocket endpoint (not implemented)
    Accepts connection to prevent 403 errors but immediately closes
    """
    await websocket.accept()
    # Silently close - no logging to reduce noise
    await websocket.close(code=1000, reason="WebSocket functionality not implemented - use REST API")


if __name__ == "__main__":
    import uvicorn
    
    logger.info("Starting Binance Pairs Monitor API...")
    logger.info("Swagger UI will be available at: http://localhost:8000/docs")
    logger.info("ReDoc documentation at: http://localhost:8000/redoc")
    
    uvicorn.run(
        "binance_api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="warning",
        access_log=False  # Disable access logs to hide connection messages
    )
