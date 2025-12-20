// TradingViewWidget – embed official TradingView chart
import { useEffect, useRef } from 'react';

/**
 * Props:
 *   - symbol (string): e.g. "BINANCE:BTCUSDT"
 *   - width (string, optional): CSS width, default "100%"
 *   - height (string, optional): CSS height, default "400px"
 */
export default function TradingViewWidget({ symbol, width = '100%', height = '400px' }) {
  const containerRef = useRef(null);

  useEffect(() => {
    // Clear any previous widget content
    if (containerRef.current) containerRef.current.innerHTML = '';

    // Load TradingView script
    const script = document.createElement('script');
    script.type = 'text/javascript';
    script.src = 'https://s3.tradingview.com/tv.js';
    script.async = true;

    script.onload = () => {
      // TradingView creates a global `TradingView` object
      // eslint-disable-next-line no-undef
      new window.TradingView.widget({
        autosize: true,
        symbol,
        interval: '1',
        timezone: 'Etc/UTC',
        theme: 'dark',
        style: '1',
        locale: 'en',
        toolbar_bg: '#222',
        enable_publishing: false,
        hide_top_toolbar: false,
        hide_legend: false,
        container_id: containerRef.current?.id,
      });
    };

    containerRef.current?.appendChild(script);
  }, [symbol]);

  return <div id={`tv-${symbol}`} ref={containerRef} style={{ width, height }} />;
}
