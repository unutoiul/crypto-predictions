"""
Binance API Routes
Handles all Binance data fetching endpoints
"""
from fastapi import APIRouter, HTTPException, Path, Query
import requests
from datetime import datetime
import logging

from http_client import session as http
from settings import BINANCE_API_BASE

router = APIRouter()
logger = logging.getLogger(__name__)

# Not altcoins: stablecoins, fiat, wrapped / pegged assets.
EXCLUDED_SYMBOLS = {
    'USDC', 'BUSD', 'TUSD', 'USDP', 'DAI', 'FDUSD', 'USD1', 'USDD', 'GUSD', 'USDJ', 'UST', 'USTC', 'USDS',
    'FRAX', 'LUSD', 'SUSD', 'CUSD', 'EURC', 'EURT', 'EUR', 'GBP', 'AUD', 'BRL', 'BIDR', 'IDRT',
    'WBTC', 'WETH', 'BTCB', 'WBNB', 'STETH', 'CBETH', 'RETH',
    'BFUSD', 'PAXG', 'XAUT',
    'RLUSD', 'RWUSD', 'PYUSD', 'USDE', 'XUSD', 'AEUR', 'U',
}


@router.get("/pairs")
async def get_all_pairs():
    """Get all USDT trading pairs from Binance"""
    try:
        response = http.get(f"{BINANCE_API_BASE}/exchangeInfo", timeout=10)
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
        response = http.get(f"{BINANCE_API_BASE}/ticker/24hr", timeout=10)
        response.raise_for_status()
        tickers = response.json()
        
        high_volume_pairs = []
        for ticker in tickers:
            if ticker['symbol'].endswith('USDT'):
                base_asset = ticker['symbol'][:-4]
                if base_asset in EXCLUDED_SYMBOLS:
                    continue
                quote_volume = float(ticker['quoteVolume'])
                if quote_volume >= min_volume:
                    high_volume_pairs.append({
                        'symbol': base_asset,
                        'pair': f'{base_asset}/USDT',
                        'binance_symbol': ticker['symbol'],
                        'price': float(ticker['lastPrice']),
                        'price_change_percent_24h': float(ticker['priceChangePercent']),
                        'volume_24h': float(ticker['volume']),
                        'quote_volume_24h': quote_volume,
                        'quote_volume_24h_usdt': quote_volume,
                        'trades_24h': int(ticker['count'])
                    })

        high_volume_pairs.sort(key=lambda x: x['quote_volume_24h'], reverse=True)
        return {'pairs': high_volume_pairs[:limit], 'count': len(high_volume_pairs[:limit])}
    except Exception as e:
        logger.error(f"Error fetching high volume pairs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/pairs/{symbol}")
async def get_pair_details(
    symbol: str = Path(..., pattern=r"^[A-Za-z0-9]+$", description="Base asset symbol (e.g., BTC, ETH, SOL)")
):
    """Get 24h statistics for one USDT pair"""
    try:
        response = http.get(
            f"{BINANCE_API_BASE}/ticker/24hr",
            params={'symbol': f'{symbol.upper()}USDT'},
            timeout=10
        )
        if response.status_code == 400:
            raise HTTPException(status_code=404, detail=f"Pair {symbol.upper()}/USDT not found")
        response.raise_for_status()
        ticker = response.json()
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
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching pair details: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/chart/{symbol}")
async def get_chart_data(
    symbol: str,
    limit: int = Query(100, description="Number of candles (max 1000)")
):
    """Get OHLCV chart data for a symbol"""
    try:
        response = http.get(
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
