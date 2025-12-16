import { useState } from 'react';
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
import SignalCard from './SignalCard';
import CorrelationHeatmap from './CorrelationHeatmap';

function Dashboard({ signals, btcMovement, prices, connected }) {
  const [sortBy, setSortBy] = useState('symbol'); // 'symbol', 'probability', 'confidence'
  const [filterConfidence, setFilterConfidence] = useState('all'); // '  all', 'high', 'medium', 'low'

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
            <Box>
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

      {/* Signal Grid */}
      <Grid container spacing={3}>
        {sortedSignals.map((signal) => (
          <Grid item xs={12} sm={6} md={4} lg={3} key={signal.symbol}>
            <SignalCard signal={signal} />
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
