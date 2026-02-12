"""
Data Management Routes
Handles data download, storage, and management
"""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
import requests
from requests.exceptions import ReadTimeout, Timeout, ConnectionError
from datetime import datetime
import logging
import os
import csv
import json
from pathlib import Path

router = APIRouter()
logger = logging.getLogger(__name__)

BINANCE_API_BASE = os.getenv("BINANCE_API_BASE", "https://api.binance.com/api/v3")
# Use absolute path based on this file's location
DATA_DIR = Path(__file__).parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


@router.get("/download/{symbol}")
async def download_data(
    symbol: str,
    interval: str = Query("1m", description="Timeframe (1m, 5m, 15m, 1h, 4h, 1d)"),
    start_date: str = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: str = Query(None, description="End date (YYYY-MM-DD)")
):
    """Download and save OHLCV data for a symbol as CSV"""
    try:
        # Parse date range
        if start_date:
            start_dt = datetime.strptime(start_date, '%Y-%m-%d')
            start_ms = int(start_dt.timestamp() * 1000)
        else:
            start_ms = None
        
        if end_date:
            end_dt = datetime.strptime(end_date, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            end_ms = int(end_dt.timestamp() * 1000)
        else:
            end_ms = int(datetime.now().timestamp() * 1000)
        
        # Fetch all candles by time chunks (Binance max 1000 per request)
        interval_minutes_map = {
            "1m": 1,
            "5m": 5,
            "15m": 15,
            "1h": 60,
            "4h": 240,
            "1d": 1440
        }
        interval_minutes = interval_minutes_map.get(interval, 1)
        interval_ms = interval_minutes * 60 * 1000
        max_candles_per_chunk = 1000
        chunk_ms = interval_ms * max_candles_per_chunk

        all_klines = []
        if start_ms is None:
            # If no start date provided, just fetch the latest 1000 candles
            current_start = None
            chunk_ranges = [(None, end_ms)]
        else:
            chunk_ranges = []
            current_start = start_ms
            while current_start <= end_ms:
                chunk_end = min(current_start + chunk_ms - 1, end_ms)
                chunk_ranges.append((current_start, chunk_end))
                current_start = chunk_end + 1

        for chunk_index, (chunk_start, chunk_end) in enumerate(chunk_ranges, start=1):
            current_start = chunk_start
            while True:
                params = {
                    'symbol': f'{symbol.upper()}USDT',
                    'interval': interval,
                    'limit': 1000
                }
                if current_start is not None:
                    params['startTime'] = current_start
                if chunk_end is not None:
                    params['endTime'] = chunk_end

                response = requests.get(
                    f'{BINANCE_API_BASE}/klines',
                    params=params,
                    timeout=30
                )
                response.raise_for_status()
                klines = response.json()

                if not klines:
                    break

                if chunk_end is not None:
                    klines = [k for k in klines if int(k[0]) <= chunk_end]

                all_klines.extend(klines)

                # Stop if we hit the end of this chunk
                if chunk_end is not None and klines and int(klines[-1][0]) >= chunk_end:
                    break

                # If we got less than 1000, we've reached the end of this chunk
                if len(klines) < 1000:
                    break

                # Move start time to after the last candle
                current_start = int(klines[-1][0]) + 1
        
        klines = all_klines
        
        candles = []
        for kline in klines:
            candles.append({
                'timestamp': int(kline[0]),
                'datetime': datetime.fromtimestamp(int(kline[0]) / 1000).isoformat(),
                'open': float(kline[1]),
                'high': float(kline[2]),
                'low': float(kline[3]),
                'close': float(kline[4]),
                'volume': float(kline[5]),
                'quote_volume': float(kline[7]),
                'trades': int(kline[8])
            })
        
        # Get start and end dates from the data
        if candles:
            start_date = datetime.fromtimestamp(candles[0]['timestamp'] / 1000).strftime('%Y-%m-%d')
            end_date = datetime.fromtimestamp(candles[-1]['timestamp'] / 1000).strftime('%Y-%m-%d')
        else:
            start_date = end_date = datetime.now().strftime('%Y-%m-%d')
        
        # Save to CSV file with full pair name and date range
        # Format: BTC-USDT_1m_2026-01-01_to_2026-02-05.csv
        pair_name = f"{symbol.upper()}-USDT"
        filename = DATA_DIR / f"{pair_name}_{interval}_{start_date}_to_{end_date}.csv"
        
        # Write CSV file
        with open(filename, 'w', newline='') as f:
            writer = csv.writer(f)
            # Write header
            writer.writerow(['timestamp', 'datetime', 'open', 'high', 'low', 'close', 'volume', 'quote_volume', 'trades'])
            # Write data rows
            for candle in candles:
                writer.writerow([
                    candle['timestamp'],
                    candle['datetime'],
                    candle['open'],
                    candle['high'],
                    candle['low'],
                    candle['close'],
                    candle['volume'],
                    candle['quote_volume'],
                    candle['trades']
                ])
        
        file_exists = filename.exists()
        logger.info(
            f"✅ Downloaded and saved {len(candles)} candles for {symbol.upper()}/{interval} "
            f"to {filename} (exists={file_exists})"
        )
        
        return {
            'symbol': symbol.upper(),
            'pair': f'{symbol.upper()}/USDT',
            'binance_symbol': pair_name,
            'interval': interval,
            'start_date': start_date,
            'end_date': end_date,
            'candles': candles,
            'count': len(candles),
            'saved_to': str(filename),
            'saved_to_exists': file_exists,
            'data_dir': str(DATA_DIR),
            'timestamp': datetime.now().isoformat()
        }
    except (ReadTimeout, Timeout) as e:
        message = (
            "Binance API request timed out while downloading candles. "
            "This usually happens with large date ranges or slow network responses. "
            "Try a shorter date range or fewer pairs."
        )
        logger.error(f"Error downloading data (timeout): {e}")
        raise HTTPException(status_code=504, detail=message)
    except ConnectionError as e:
        message = "Network connection error while contacting Binance."
        logger.error(f"Error downloading data (connection): {e}")
        raise HTTPException(status_code=502, detail=message)
    except Exception as e:
        logger.error(f"Error downloading data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _format_sse_event(payload, event_name=None):
    data = json.dumps(payload)
    if event_name:
        return f"event: {event_name}\ndata: {data}\n\n"
    return f"data: {data}\n\n"


@router.get("/download/stream/{symbol}")
def download_data_stream(
    symbol: str,
    interval: str = Query("1m", description="Timeframe (1m, 5m, 15m, 1h, 4h, 1d)"),
    start_date: str = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: str = Query(None, description="End date (YYYY-MM-DD)")
):
    """Stream download progress logs as Server-Sent Events."""

    def event_generator():
        try:
            yield _format_sse_event(
                {"message": f"Starting download for {symbol.upper()}/{interval}", "type": "info"},
                event_name="log"
            )

            # Parse date range
            if start_date:
                start_dt = datetime.strptime(start_date, '%Y-%m-%d')
                start_ms = int(start_dt.timestamp() * 1000)
            else:
                start_ms = None

            if end_date:
                end_dt = datetime.strptime(end_date, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
                end_ms = int(end_dt.timestamp() * 1000)
            else:
                end_ms = int(datetime.now().timestamp() * 1000)

            # Fetch all candles by time chunks (Binance max 1000 per request)
            interval_minutes_map = {
                "1m": 1,
                "5m": 5,
                "15m": 15,
                "1h": 60,
                "4h": 240,
                "1d": 1440
            }
            interval_minutes = interval_minutes_map.get(interval, 1)
            interval_ms = interval_minutes * 60 * 1000
            max_candles_per_chunk = 1000
            chunk_ms = interval_ms * max_candles_per_chunk

            all_klines = []
            if start_ms is None:
                current_start = None
                chunk_ranges = [(None, end_ms)]
            else:
                chunk_ranges = []
                current_start = start_ms
                while current_start <= end_ms:
                    chunk_end = min(current_start + chunk_ms - 1, end_ms)
                    chunk_ranges.append((current_start, chunk_end))
                    current_start = chunk_end + 1

            for chunk_index, (chunk_start, chunk_end) in enumerate(chunk_ranges, start=1):
                current_start = chunk_start
                while True:
                    params = {
                        'symbol': f'{symbol.upper()}USDT',
                        'interval': interval,
                        'limit': 1000
                    }
                    if current_start is not None:
                        params['startTime'] = current_start
                    if chunk_end is not None:
                        params['endTime'] = chunk_end

                    response = requests.get(
                        f'{BINANCE_API_BASE}/klines',
                        params=params,
                        timeout=30
                    )
                    response.raise_for_status()
                    klines = response.json()

                    if not klines:
                        break

                    if chunk_end is not None:
                        klines = [k for k in klines if int(k[0]) <= chunk_end]

                    all_klines.extend(klines)
                    message = (
                        f"Fetched {len(klines)} candles for {symbol} "
                        f"(chunk {chunk_index}/{len(chunk_ranges)}), total: {len(all_klines)}"
                    )
                    logger.debug(message)
                    yield _format_sse_event({"message": message, "type": "info"}, event_name="log")

                    if chunk_end is not None and klines and int(klines[-1][0]) >= chunk_end:
                        break

                    if len(klines) < 1000:
                        break

                    current_start = int(klines[-1][0]) + 1

            klines = all_klines

            candles = []
            for kline in klines:
                candles.append({
                    'timestamp': int(kline[0]),
                    'datetime': datetime.fromtimestamp(int(kline[0]) / 1000).isoformat(),
                    'open': float(kline[1]),
                    'high': float(kline[2]),
                    'low': float(kline[3]),
                    'close': float(kline[4]),
                    'volume': float(kline[5]),
                    'quote_volume': float(kline[7]),
                    'trades': int(kline[8])
                })

            if candles:
                resolved_start_date = datetime.fromtimestamp(candles[0]['timestamp'] / 1000).strftime('%Y-%m-%d')
                resolved_end_date = datetime.fromtimestamp(candles[-1]['timestamp'] / 1000).strftime('%Y-%m-%d')
            else:
                resolved_start_date = resolved_end_date = datetime.now().strftime('%Y-%m-%d')

            pair_name = f"{symbol.upper()}-USDT"
            filename = DATA_DIR / f"{pair_name}_{interval}_{resolved_start_date}_to_{resolved_end_date}.csv"

            with open(filename, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['timestamp', 'datetime', 'open', 'high', 'low', 'close', 'volume', 'quote_volume', 'trades'])
                for candle in candles:
                    writer.writerow([
                        candle['timestamp'],
                        candle['datetime'],
                        candle['open'],
                        candle['high'],
                        candle['low'],
                        candle['close'],
                        candle['volume'],
                        candle['quote_volume'],
                        candle['trades']
                    ])

            file_exists = filename.exists()
            summary_message = (
                f"Downloaded and saved {len(candles)} candles for {symbol.upper()}/{interval} "
                f"to {filename} (exists={file_exists})"
            )
            logger.debug(summary_message)
            yield _format_sse_event({"message": f"✅ {summary_message}", "type": "success"}, event_name="log")

            yield _format_sse_event(
                {
                    "symbol": symbol.upper(),
                    "pair": f"{symbol.upper()}/USDT",
                    "binance_symbol": pair_name,
                    "interval": interval,
                    "start_date": resolved_start_date,
                    "end_date": resolved_end_date,
                    "count": len(candles),
                    "saved_to": str(filename),
                    "saved_to_exists": file_exists,
                    "data_dir": str(DATA_DIR),
                    "timestamp": datetime.now().isoformat()
                },
                event_name="done"
            )
        except (ReadTimeout, Timeout) as e:
            message = (
                "Binance API request timed out while downloading candles. "
                "Try a shorter date range or fewer pairs."
            )
            logger.error(f"Error downloading data (timeout): {e}")
            yield _format_sse_event({"message": message, "type": "error"}, event_name="failed")
        except ConnectionError as e:
            message = "Network connection error while contacting Binance."
            logger.error(f"Error downloading data (connection): {e}")
            yield _format_sse_event({"message": message, "type": "error"}, event_name="failed")
        except Exception as e:
            logger.error(f"Error downloading data: {e}")
            yield _format_sse_event({"message": str(e), "type": "error"}, event_name="failed")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive"
        }
    )


@router.get("/list")
async def list_downloaded_data():
    """List all downloaded data files"""
    try:
        files = []
        # Match all CSV files in data directory
        for file in DATA_DIR.glob("*.csv"):
            try:
                # Parse filename: BTC-USDT_1m_2026-01-01_to_2026-02-05.csv
                parts = file.stem.split('_')
                if len(parts) >= 4 and parts[2] == 'to':
                    # Old format without 'to': BTCUSDT_1m_20260101_20260205.csv
                    binance_symbol = parts[0]
                    interval = parts[1]
                    start_date_str = parts[2]
                    end_date_str = parts[3]
                    start_date = f"{start_date_str[:4]}-{start_date_str[4:6]}-{start_date_str[6:]}" if len(start_date_str) == 8 else start_date_str
                    end_date = f"{end_date_str[:4]}-{end_date_str[4:6]}-{end_date_str[6:]}" if len(end_date_str) == 8 else end_date_str
                elif len(parts) >= 5 and parts[3] == 'to':
                    # New format: BTC-USDT_1m_2026-01-01_to_2026-02-05.csv
                    binance_symbol = parts[0]
                    interval = parts[1]
                    start_date = parts[2]
                    end_date = parts[4]
                else:
                    binance_symbol = parts[0] if parts else file.stem
                    interval = parts[1] if len(parts) > 1 else 'unknown'
                    start_date = end_date = 'unknown'
                
                # Get symbol from pair name (e.g., BTC-USDT -> BTC)
                symbol = binance_symbol.split('-')[0] if '-' in binance_symbol else (binance_symbol[:-4] if binance_symbol.endswith('USDT') else binance_symbol)
                
                # Count lines in CSV (minus header)
                with open(file, 'r') as f:
                    candle_count = sum(1 for _ in f) - 1
                
                files.append({
                    'filename': file.name,
                    'symbol': symbol,
                    'pair': f"{symbol}/USDT",
                    'binance_symbol': binance_symbol.replace('-', ''),
                    'interval': interval,
                    'start_date': start_date,
                    'end_date': end_date,
                    'candle_count': candle_count,
                    'downloaded_at': datetime.fromtimestamp(file.stat().st_mtime).isoformat(),
                    'size_kb': round(file.stat().st_size / 1024, 2)
                })
            except Exception as e:
                logger.warning(f"Could not read {file.name}: {e}")
        
        # Sort by downloaded_at descending (newest first)
        files.sort(key=lambda x: x.get('downloaded_at', ''), reverse=True)
        
        return {'files': files, 'count': len(files)}
    except Exception as e:
        logger.error(f"Error listing data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/delete/{filename}")
async def delete_data(filename: str):
    """Delete a downloaded data file by filename"""
    try:
        filename = DATA_DIR / filename
        if filename.exists():
            filename.unlink()
            logger.info(f"🗑️ Deleted {filename}")
            return {'success': True, 'message': f'Deleted {filename.name}'}
        else:
            raise HTTPException(status_code=404, detail="File not found")
    except Exception as e:
        logger.error(f"Error deleting data: {e}")
        raise HTTPException(status_code=500, detail=str(e))
