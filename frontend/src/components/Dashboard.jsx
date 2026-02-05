import { useState, useEffect } from 'react';
import {
  Box,
  Card,
  CardContent,
  Typography,
  Grid,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  Alert,
  Chip,
} from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import ShowChartIcon from '@mui/icons-material/ShowChart';
import SignalCard from './SignalCard';
import CorrelationHeatmap from './CorrelationHeatmap';
import chartDataService from '../services/chartData';

function Dashboard({ signals, btcMovement, prices, connected }) {
  const [sortBy, setSortBy] = useState('symbol'); // 'symbol', 'probability', 'confidence'
  const [filterConfidence, setFilterConfidence] = useState('all'); // 'all', 'high', 'medium', 'low'
  const [chartData, setChartData] = useState({}); // Historical OHLCV chart data
  const [loadingCharts, setLoadingCharts] = useState(false);

  // Live data fetching disabled
  // Fetch historical chart data on mount
  // useEffect(() => {
  //   const fetchHistoricalData = async () => {
  //     console.log('Fetching historical chart data...');
  //     setLoadingCharts(true);
  //     
  //     // Get all unique symbols from signals
  //     const symbols = Array.from(new Set([
  //       'BTC',
  //       ...signals.map(s => s.symbol),
  //       'ETH', 'BNB', 'XRP', 'ADA', 'SOL', 'DOGE', 'AVAX', 'MATIC' // Default coins
  //     ]));
  //     
  //     const data = await chartDataService.getMultipleCharts(symbols, 100);
  //     setChartData(data);
  //     setLoadingCharts(false);
  //     
  //     console.log(`Loaded historical data for ${Object.keys(data).length} symbols`);
  //   };
  //   
  //   fetchHistoricalData();
  // }, []); // Run once on mount

  // Merge live price updates with historical data
  // useEffect(() => {
  //   if (prices && Object.keys(prices).length > 0) {
  //     setChartData(prev => {
  //       const updated = { ...prev };
  //       
  //       Object.keys(prices).forEach(symbol => {
  //         if (!updated[symbol]) {
  //           // Initialize if we don't have historical data yet
  //           updated[symbol] = [];
  //         }
  //         
  //         // Create new candle from live price
  //         const timestamp = Date.now();
  //         const price = prices[symbol];
  //         
  //         const lastCandle = updated[symbol][updated[symbol].length - 1];
  //         
  //         // If this is a new minute, create new candle; otherwise update last candle
  //         if (lastCandle) {
  //           const lastTime = lastCandle.timestamp;
  //           const currentMinute = Math.floor(timestamp / 60000) * 60000;
  //           const lastMinute = Math.floor(lastTime / 60000) * 60000;
  //           
  //           if (currentMinute > lastMinute) {
  //             // New candle
  //             updated[symbol] = [
  //               ...updated[symbol],
  //               {
  //                 timestamp: currentMinute,
  //                 open: price,
  //                 high: price,
  //                 low: price,
  //                 close: price,
  //                 volume: 0
  //               }
  //             ].slice(-100); // Keep last 100
  //           } else {
  //             // Update existing candle
  //             updated[symbol] = [...updated[symbol]];
  //             const idx = updated[symbol].length - 1;
  //             updated[symbol][idx] = {
  //               ...updated[symbol][idx],
  //               high: Math.max(updated[symbol][idx].high, price),
  //               low: Math.min(updated[symbol][idx].low, price),
  //               close: price
  //             };
  //           }
  //         } else {
  //           // First candle
  //           updated[symbol] = [{
  //             timestamp: Math.floor(timestamp / 60000) * 60000,
  //             open: price,
  //             high: price,
  //             low: price,
  //             close: price,
  //             volume: 0
  //           }];
  //         }
  //       });
  //       
  //       return updated;
  //     });
  //   }
  // }, [prices]);

  // Filter signals based on confidence
  const filteredSignals = signals.filter((signal) => {
    if (filterConfidence === 'all') return true;
    return signal.confidence === filterConfidence;
  });

  // Sort signals
  const sortedSignals = [...filteredSignals].sort((a, b) => {
    switch (sortBy) {
      case 'probability':
        return Math.max(b.probability_up, b.probability_down) - Math.max(a.probability_up, a.probability_down);
      case 'confidence':
        const confOrder = { high: 3, medium: 2, low: 1 };
        return confOrder[b.confidence] - confOrder[a.confidence];
      case 'symbol':
      default:
        return a.symbol.localeCompare(b.symbol);
    }
  });

  // Calculate BTC price change percentage
  const btcPriceChange = btcMovement?.pct_change || 0;
  const btcPrice = prices.BTC || 0;

  return (
    <Box>
      {/* BTC Movement Indicator */}
      <Card
        elevation={3}
        sx={{
          mb: 3,
          bgcolor: btcPriceChange > 0 ? 'rgba(76, 175, 80, 0.1)' : 'rgba(244, 67, 54, 0.1)',
          borderLeft: 6,
          borderColor: btcPriceChange > 0 ? 'primary.main' : 'secondary.main',
        }}
      >
        <CardContent>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <Box sx={{ width: '100vw', mx: 0, px: 2 }}>
              <Typography variant="h5" component="div" gutterBottom>
                Bitcoin (BTC)
              </Typography>
              <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
                <Typography variant="h3" component="div">
                  ${btcPrice.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </Typography>
                <Chip
                  icon={btcPriceChange > 0 ? <TrendingUpIcon /> : <TrendingDownIcon />}
                  label={`${btcPriceChange > 0 ? '+' : ''}${btcPriceChange.toFixed(2)}%`}
                  color={btcPriceChange > 0 ? 'primary' : 'secondary'}
                  sx={{ fontSize: '1.1rem', fontWeight: 'bold', height: 40 }}
                />
              </Box>
            </Box>
            {btcMovement && (
              <Box sx={{ textAlign: 'right' }}>
                <Typography variant="body2" color="text.secondary">
                  Movement Detected
                </Typography>
                <Typography variant="body1" color="text.primary">
                  {new Date(btcMovement.timestamp * 1000).toLocaleTimeString()}
                </Typography>
              </Box>
            )}
          </Box>
        </CardContent>
      </Card>

      {/* Controls */}
      <Box sx={{ mb: 3, display: 'flex', gap: 2, flexWrap: 'wrap' }}>
        <FormControl size="small" sx={{ minWidth: 150 }}>
          <InputLabel>Sort By</InputLabel>
          <Select value={sortBy} label="Sort By" onChange={(e) => setSortBy(e.target.value)}>
            <MenuItem value="symbol">Symbol (A-Z)</MenuItem>
            <MenuItem value="probability">Probability</MenuItem>
            <MenuItem value="confidence">Confidence</MenuItem>
          </Select>
        </FormControl>

        <FormControl size="small" sx={{ minWidth: 150 }}>
          <InputLabel>Filter Confidence</InputLabel>
          <Select
            value={filterConfidence}
            label="Filter Confidence"
            onChange={(e) => setFilterConfidence(e.target.value)}
          >
            <MenuItem value="all">All</MenuItem>
            <MenuItem value="high">High Only</MenuItem>
            <MenuItem value="medium">Medium Only</MenuItem>
            <MenuItem value="low">Low Only</MenuItem>
          </Select>
        </FormControl>

        <Box sx={{ flexGrow: 1 }} />

        <Typography variant="body2" color="text.secondary" sx={{ display: 'flex', alignItems: 'center' }}>
          Showing {sortedSignals.length} of {signals.length} signals
        </Typography>
      </Box>

      {/* Status message */}
      {!connected && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          Disconnected from server. Attempting to reconnect...
        </Alert>
      )}

      {signals.length === 0 && connected && (
        <Alert severity="info" sx={{ mb: 3 }}>
          Waiting for BTC movement... Signals will appear when BTC moves &gt;0.1% in 10 seconds.
        </Alert>
      )}

      {/* Chart Instructions */}
      {signals.length > 0 && (
        <Alert severity="info" sx={{ mb: 3 }} icon={<ShowChartIcon />}>
          <strong>💡 Tip:</strong> Click the 📊 chart icon on any signal card to view price history!
        </Alert>
      )}

      {/* Signal Grid */}
      <Grid container spacing={3}>
        {sortedSignals.map((signal) => (
          <Grid item xs={12} sm={6} md={4} lg={3} key={signal.symbol}>
            <SignalCard 
              signal={signal} 
              chartData={chartData[signal.symbol] || []}
              loadingChart={loadingCharts}
            />
          </Grid>
        ))}
      </Grid>

      {/* Correlation Heatmap (if we have signals) */}
      {signals.length > 0 && (
        <Box sx={{ mt: 4 }}>
          <CorrelationHeatmap signals={signals} />
        </Box>
      )}
    </Box>
  );
}

export default Dashboard;
