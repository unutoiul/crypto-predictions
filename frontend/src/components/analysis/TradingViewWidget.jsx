// TradingViewWidget – embed official TradingView chart
import { useEffect, useRef } from 'react';
import { useTheme } from '@mui/material/styles';

/**
 * Props:
 *   - symbol (string): e.g. "BINANCE:BTCUSDT"
 *   - compareSymbols (array): e.g. ["BINANCE:ETHUSDT", "BINANCE:SOLUSDT"]
 *   - width (string, optional): CSS width, default "100%"
 *   - height (string, optional): CSS height, default "400px"
 */
export default function TradingViewWidget({
  symbol,
  compareSymbols = [],
  width = '100%',
  height = '400px'
}) {
  const containerRef = useRef(null);
  const { palette } = useTheme();

  const widgetId = `tv-${symbol.replace(/[^a-zA-Z0-9-_]/g, '')}`;

  useEffect(() => {
    // Clear any previous widget content
    if (containerRef.current) containerRef.current.innerHTML = '';
    let cancelled = false;

    // Load TradingView script
    const script = document.createElement('script');
    script.type = 'text/javascript';
    script.src = 'https://s3.tradingview.com/tv.js';
    script.async = true;

    script.onload = () => {
      if (cancelled) return;
      // TradingView creates a global `TradingView` object
      new window.TradingView.widget({
        autosize: true,
        symbol,
        compareSymbols: compareSymbols.map((compareSymbol) => ({
          symbol: compareSymbol,
          position: 'overlay'
        })),
        interval: '1',
        timezone: 'Etc/UTC',
        theme: palette.mode,
        style: '1',
        locale: 'en',
        toolbar_bg: palette.background.paper,
        enable_publishing: false,
        hide_top_toolbar: false,
        hide_legend: false,
        container_id: containerRef.current?.id,
      });
    };

    containerRef.current?.appendChild(script);
    return () => {
      cancelled = true;
    };
  }, [symbol, compareSymbols, palette]);

  return <div id={widgetId} ref={containerRef} style={{ width, height }} />;
}
