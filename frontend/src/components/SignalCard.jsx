import { Card, CardContent, Typography, Box, LinearProgress, Chip, Rating, Grow, IconButton, Collapse } from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import RemoveCircleIcon from '@mui/icons-material/RemoveCircle';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import InsertChartOutlinedIcon from '@mui/icons-material/InsertChartOutlined';
import ShowChartIcon from '@mui/icons-material/ShowChart';
import { useEffect, useState } from 'react';
import Highcharts from 'highcharts/highstock';
import HighchartsReact from 'highcharts-react-official';
import TradingViewWidget from './TradingViewWidget';

function SignalCard({ signal, chartData = [], loadingChart = false }) {
  const [animate, setAnimate] = useState(false);
  const [showChart, setShowChart] = useState(false);
  const [useTradingView, setUseTradingView] = useState(false);

  // Trigger animation when signal updates
  useEffect(() => {
    setAnimate(true);
    const timer = setTimeout(() => setAnimate(false), 600);
    return () => clearTimeout(timer);
  }, [signal.timestamp]);

  // Determine signal color
  const getSignalColor = () => {
    if (signal.signal === 'BUY') return 'primary';
    if (signal.signal === 'SELL') return 'secondary';
    return 'default';
  };

  // Determine signal icon
  const getSignalIcon = () => {
    if (signal.signal === 'BUY') return <TrendingUpIcon />;
    if (signal.signal === 'SELL') return <TrendingDownIcon />;
    return <RemoveCircleIcon />;
  };

  // Determine fake breakout color
  const getFakeBreakoutColor = () => {
    const prob = signal.fake_breakout_probability;
    if (prob < 0.2) return 'success'; // Green - safe
    if (prob < 0.5) return 'warning'; // Orange - caution
    return 'error'; // Red - high risk
  };

  // Format fake breakout text
  const getFakeBreakoutText = () => {
    const prob = (signal.fake_breakout_probability * 100).toFixed(0);
    return `${prob}% Fake Breakout Risk`;
  };

  // Get breakout type icon
  const getBreakoutIcon = () => {
    if (signal.breakout_type === 'bull_trap') return '↑⚠️';
    if (signal.breakout_type === 'bear_trap') return '↓⚠️';
    return '';
  };

  // Calculate time ago
  const getTimeAgo = () => {
    const now = Date.now() / 1000;
    const diff = now - signal.timestamp;
    if (diff < 60) return `${Math.floor(diff)}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
  };

  // Confidence to stars (1-5)
  const getConfidenceStars = () => {
    if (signal.confidence === 'high') return 5;
    if (signal.confidence === 'medium') return 3;
    return 1;
  };

  // Get price change color
  const getPriceChangeColor = () => {
    if (signal.expected_movement.startsWith('+')) return 'primary.main';
    if (signal.expected_movement.startsWith('-')) return 'secondary.main';
    return 'text.secondary';
  };

  // Prepare chart data (convert OHLCV to candlestick format)
  const prepareChartData = () => {
    if (!chartData || chartData.length === 0) {
      // Fallback to simple line
      return [[Date.now(), signal.current_price]];
    }

    // Convert OHLCV to [timestamp, open, high, low, close] format
    return chartData.map(candle => [
      candle.timestamp,
      candle.open,
      candle.high,
      candle.low,
      candle.close
    ]);
  };

  // Highcharts options for candlestick chart
  const chartOptions = {
    chart: {
      type: 'candlestick',
      backgroundColor: '#ffffff',
      height: 300,
    },
    title: {
      text: `${signal.symbol} - Last 100 Candles (1min)`,
      style: { color: '#212121', fontSize: '14px', fontWeight: '500' },
    },
    xAxis: {
      type: 'datetime',
      labels: { 
        style: { color: '#616161' },
        format: '{value:%H:%M}'
      },
      gridLineColor: '#e0e0e0',
    },
    yAxis: {
      title: { text: 'Price (USDT)', style: { color: '#424242' } },
      labels: { style: { color: '#616161' } },
      gridLineColor: '#e0e0e0',
    },
    tooltip: {
      split: false,
      formatter: function () {
        return `<b>${signal.symbol}</b><br/>` +
               `Time: ${Highcharts.dateFormat('%H:%M:%S', this.x)}<br/>` +
               `Open: $${this.point.open?.toFixed(2) || 'N/A'}<br/>` +
               `High: $${this.point.high?.toFixed(2) || 'N/A'}<br/>` +
               `Low: $${this.point.low?.toFixed(2) || 'N/A'}<br/>` +
               `Close: $${this.point.close?.toFixed(2) || 'N/A'}`;
      },
    },
    plotOptions: {
      candlestick: {
        color: '#d32f2f',  // Red for down candles
        upColor: '#2e7d32', // Green for up candles
        lineColor: '#d32f2f',
        upLineColor: '#2e7d32',
      },
    },
    series: [
      {
        name: signal.symbol,
        data: prepareChartData(),
      },
    ],
    rangeSelector: {
      enabled: false
    },
    navigator: {
      enabled: false
    },
    scrollbar: {
      enabled: false
    },
    credits: { enabled: false },
    legend: { enabled: false },
  };

  return (
    <Grow in={true} timeout={300}>
      <Card
        elevation={animate ? 8 : 3}
        sx={{
          height: '100%',
          transition: 'all 0.3s ease-in-out',
          transform: animate ? 'scale(1.02)' : 'scale(1)',
          '&:hover': {
            elevation: 6,
            transform: 'translateY(-4px)',
          },
        }}
      >
        <CardContent>
          {/* Header: Symbol and Price */}
          <Box sx={{ mb: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Box>
              <Typography variant="h6" component="div" gutterBottom>
                {signal.symbol}
              </Typography>
              <Typography
                variant="h5"
                component="div"
                sx={{
                  color: signal.expected_movement.startsWith('+') ? 'primary.main' : signal.expected_movement.startsWith('-') ? 'secondary.main' : 'text.primary',
                }}
              >
                ${signal.current_price ? signal.current_price.toFixed(2) : 'N/A'}
              </Typography>
            </Box>
            <IconButton 
              onClick={() => setShowChart(!showChart)}
              color={showChart ? 'primary' : 'default'}
              size="small"
            >
              <ShowChartIcon />
            </IconButton>
          </Box>

          {/* Chart (Collapsible) */}
          <Collapse in={showChart}>
            <Box sx={{ mb: 2, mt: 2 }}>
              {loadingChart ? (
                <Typography variant="body2" color="text.secondary" align="center">
                  Loading historical data...
                </Typography>
              ) : chartData.length === 0 ? (
                <Typography variant="body2" color="text.secondary" align="center">
                  No chart data available
                </Typography>
              ) : (
                <>
                  <Chip 
                    label={`${chartData.length} candles`} 
                    size="small" 
                    sx={{ mb: 1 }}
                    color="primary"
                    variant="outlined"
                  />
                  <HighchartsReact highcharts={Highcharts} options={chartOptions} />
                </>
              )}
            </Box>
          </Collapse>

          {/* Probability Bars */}
          <Box sx={{ mb: 2 }}>
            {/* UP Probability */}
            <Box sx={{ mb: 1 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                <Typography variant="body2" color="text.secondary">
                  UP
                </Typography>
                <Typography variant="body2" fontWeight="bold" color="primary.main">
                  {(signal.probability_up * 100).toFixed(0)}%
                </Typography>
              </Box>
              <LinearProgress
                variant="determinate"
                value={signal.probability_up * 100}
                sx={{
                  height: 8,
                  borderRadius: 4,
                  bgcolor: 'rgba(46, 125, 50, 0.1)',
                  '& .MuiLinearProgress-bar': {
                    bgcolor: '#2e7d32',
                  },
                }}
              />
            </Box>

            {/* DOWN Probability */}
            <Box>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                <Typography variant="body2" color="text.secondary">
                  DOWN
                </Typography>
                <Typography variant="body2" fontWeight="bold" color="secondary.main">
                  {(signal.probability_down * 100).toFixed(0)}%
                </Typography>
              </Box>
              <LinearProgress
                variant="determinate"
                value={signal.probability_down * 100}
                sx={{
                  height: 8,
                  borderRadius: 4,
                  bgcolor: 'rgba(211, 47, 47, 0.1)',
                  '& .MuiLinearProgress-bar': {
                    bgcolor: '#d32f2f',
                  },
                }}
              />
            </Box>
          </Box>

          {/* Signal Badge */}
          <Box sx={{ mb: 2, textAlign: 'center' }}>
            <Chip
              icon={getSignalIcon()}
              label={signal.signal}
              color={getSignalColor()}
              size="large"
              sx={{
                fontSize: '1rem',
                fontWeight: 'bold',
                height: 40,
                px: 2,
              }}
            />
          </Box>

          {/* Fake Breakout Indicator */}
          <Box sx={{ mb: 2, textAlign: 'center' }}>
            <Chip
              icon={<WarningAmberIcon />}
              label={`${getBreakoutIcon()} ${getFakeBreakoutText()}`}
              color={getFakeBreakoutColor()}
              variant="outlined"
              size="small"
              sx={{
                fontWeight: 500,
              }}
            />
          </Box>

          {/* Confidence Rating */}
          <Box sx={{ mb: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Rating value={getConfidenceStars()} readOnly max={5} size="small" />
          </Box>

          {/* Expected Move */}
          <Typography
            variant="body2"
            align="center"
            sx={{
              mb: 1,
              color: getPriceChangeColor(),
              fontWeight: 'bold',
            }}
          >
            {signal.expected_movement} expected
          </Typography>

          {/* Timestamp */}
          <Typography variant="caption" color="text.secondary" align="center" display="block">
            Signal {getTimeAgo()}
          </Typography>
        </CardContent>
      </Card>
    </Grow>
  );
}

export default SignalCard;
