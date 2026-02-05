"""
Binance API Routes
Handles all Binance data fetching endpoints
"""
from fastapi import APIRouter, HTTPException, Query
import requests
from datetime import datetime
import logging
import os

router = APIRouter()
logger = logging.getLogger(__name__)

BINANCE_API_BASE = os.getenv("BINANCE_API_BASE", "https://api.binance.com/api/v3")


@router.get("/pairs")
async def get_all_pairs():
    """Get all USDT trading pairs from Binance"""
    try:
        response = requests.get(f"{BINANCE_API_BASE}/exchangeInfo", timeout=10)
        response.raise_for_status()
        data = response.json()
        
        usdt_pairs = []
        for symbol_info in data['symbols']:
            if symbol_info['symbol'].endswith('USDT') and symbol_info['status'] == 'TRADING':
                base_asset = symbol_info['baseAsset']
                usdt_pairs.append({
                    'symbol': base_asset,
                    'pair': f'{base_asset}/USDT',
                    'binance_symbol': symbol_info['symbol']
                })
        
        return {'pairs': usdt_pairs, 'count': len(usdt_pairs)}
    except Exception as e:
        logger.error(f"Error fetching pairs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/pairs/high-volume")
async def get_high_volume_pairs(
    min_volume: float = Query(1000000, description="Minimum 24h volume in USDT"),
    limit: int = Query(50, description="Maximum number of pairs to return", le=200)
):
    """Get trading pairs filtered by minimum 24h volume"""
    try:
        response = requests.get(f"{BINANCE_API_BASE}/ticker/24hr", timeout=10)
        response.raise_for_status()
        tickers = response.json()
        
        high_volume_pairs = []
        for ticker in tickers:
            if ticker['symbol'].endswith('USDT'):
                quote_volume = float(ticker['quoteVolume'])
                if quote_volume >= min_volume:
                    base_asset = ticker['symbol'][:-4]
                    high_volume_pairs.append({
                        'symbol': base_asset,
                        'pair': f'{base_asset}/USDT',
                        'binance_symbol': ticker['symbol'],
                        'price': float(ticker['lastPrice']),
                        'price_change_percent_24h': float(ticker['priceChangePercent']),
                        'volume_24h': float(ticker['volume']),
                        'quote_volume_24h': quote_volume
                    })
        
        high_volume_pairs.sort(key=lambda x: x['quote_volume_24h'], reverse=True)
        return {'pairs': high_volume_pairs[:limit], 'count': len(high_volume_pairs[:limit])}
    except Exception as e:
        logger.error(f"Error fetching high volume pairs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chart/{symbol}")
async def get_chart_data(
    symbol: str,
    limit: int = Query(100, description="Number of candles (max 1000)")
):
    """Get OHLCV chart data for a symbol"""
    try:
        response = requests.get(
            f'{BINANCE_API_BASE}/klines',
            params={
                'symbol': f'{symbol.upper()}USDT',
                'interval': '1m',
                'limit': min(limit, 1000)
            },
            timeout=10
        )
        response.raise_for_status()
        klines = response.json()
        
        candles = []
        for kline in klines:
            candles.append({
                'timestamp': int(kline[0]),
                'datetime': datetime.fromtimestamp(int(kline[0]) / 1000).isoformat(),
                'open': float(kline[1]),
                'high': float(kline[2]),
                'low': float(kline[3]),
                'close': float(kline[4]),
                'volume': float(kline[5])
            })
        
        return {
            'symbol': symbol.upper(),
            'pair': f'{symbol.upper()}/USDT',
            'interval': '1m',
            'candles': candles,
            'count': len(candles)
        }
    except Exception as e:
        logger.error(f"Error fetching chart data: {e}")
        raise HTTPException(status_code=500, detail=str(e))
