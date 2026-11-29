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
import csv
import json
from pathlib import Path
import pandas as pd

from http_client import session as http
from settings import BINANCE_API_BASE, DATA_DIR

router = APIRouter()
logger = logging.getLogger(__name__)


def _find_latest_file(symbol: str, interval: str | None = None):
    symbol_prefix = f"{symbol.upper()}-USDT_"
    candidates = []
    for file in DATA_DIR.glob("*.csv"):
        if not file.stem.upper().startswith(symbol_prefix):
            continue
        parts = file.stem.split('_')
        if len(parts) < 2:
            continue
        file_interval = parts[1]
        if interval and file_interval != interval:
            continue
        candidates.append(file)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _resolve_file_by_name(filename: str):
    if not filename:
        return None
    candidate = (DATA_DIR / filename).resolve()
    if candidate.parent != DATA_DIR.resolve():
        return None
    if not candidate.exists() or candidate.suffix.lower() != '.csv':
        return None
    return candidate


def _load_returns(file_path: Path):
    df = pd.read_csv(file_path, usecols=['timestamp', 'close'])
    df = df.dropna()
    df['timestamp'] = pd.to_numeric(df['timestamp'], errors='coerce')
    df['close'] = pd.to_numeric(df['close'], errors='coerce')
    df = df.dropna()
    df = df.sort_values('timestamp')
    df = df.set_index('timestamp')
    returns = df['close'].pct_change().dropna()
    return returns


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

                response = http.get(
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

                    response = http.get(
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


@router.get("/correlations")
async def get_correlations(
    base: str | None = Query(None, description="Base symbol, e.g. BTC"),
    alts: str | None = Query(None, description="Comma-separated alt symbols"),
    base_file: str | None = Query(None, description="Base filename from /api/data/list"),
    alt_files: str | None = Query(None, description="Comma-separated alt filenames"),
    interval: str | None = Query(None, description="Optional interval filter, e.g. 1m")
):
    """Compute correlations between a base symbol and alt symbols from downloaded CSV files."""
    base_file_path = None
    alt_file_paths = []

    if base_file:
        base_file_path = _resolve_file_by_name(base_file)
        if not base_file_path:
            raise HTTPException(status_code=404, detail="Base file not found")
    elif base:
        base_symbol = base.upper()
        base_file_path = _find_latest_file(base_symbol, interval)
        if not base_file_path:
            raise HTTPException(status_code=404, detail=f"No data file found for {base_symbol}")
    else:
        raise HTTPException(status_code=400, detail="Base symbol or base file is required")

    if alt_files:
        alt_file_paths = [
            _resolve_file_by_name(name.strip())
            for name in alt_files.split(',')
            if name.strip()
        ]
        alt_file_paths = [path for path in alt_file_paths if path]
    elif alts:
        alt_symbols = [symbol.strip().upper() for symbol in alts.split(',') if symbol.strip()]
        alt_file_paths = [
            _find_latest_file(symbol, interval)
            for symbol in alt_symbols
        ]
        alt_file_paths = [path for path in alt_file_paths if path]

    if not alt_file_paths:
        raise HTTPException(status_code=400, detail="No alt symbols or files provided")

    try:
        base_returns = _load_returns(base_file_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load base data: {e}")

    correlations = []
    for alt_file in alt_file_paths:
        try:
            alt_returns = _load_returns(alt_file)
        except Exception:
            continue

        merged = pd.concat([base_returns, alt_returns], axis=1, join='inner').dropna()
        if merged.shape[0] < 2:
            corr_value = None
        else:
            corr_value = float(merged.iloc[:, 0].corr(merged.iloc[:, 1]))

        alt_symbol = alt_file.stem.split('_')[0].split('-')[0]
        correlations.append({
            'symbol': alt_symbol,
            'correlation': corr_value,
            'base_points': int(base_returns.shape[0]),
            'alt_points': int(alt_returns.shape[0]),
            'overlap_points': int(merged.shape[0])
        })

    return {
        'interval': interval,
        'correlations': correlations
    }


@router.delete("/delete/{filename}")
async def delete_data(filename: str):
    """Delete a downloaded data file by filename"""
    # Only CSV files directly inside the data folder can be deleted (no path traversal).
    target = _resolve_file_by_name(filename)
    if target is None:
        raise HTTPException(status_code=404, detail="File not found")
    try:
        target.unlink()
        logger.info(f"Deleted {target}")
        return {'success': True, 'message': f'Deleted {target.name}'}
    except Exception as e:
        logger.error(f"Error deleting data: {e}")
        raise HTTPException(status_code=500, detail=str(e))
