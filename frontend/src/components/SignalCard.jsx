import { Card, CardContent, Typography, Box, LinearProgress, Chip, Rating, Grow } from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import RemoveCircleIcon from '@mui/icons-material/RemoveCircle';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import { useEffect, useState } from 'react';

function SignalCard({ signal }) {
  const [animate, setAnimate] = useState(false);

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
          <Box sx={{ mb: 2 }}>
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
                  bgcolor: 'rgba(76, 175, 80, 0.1)',
                  '& .MuiLinearProgress-bar': {
                    bgcolor: '#4caf50',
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
                  bgcolor: 'rgba(244, 67, 54, 0.1)',
                  '& .MuiLinearProgress-bar': {
                    bgcolor: '#f44336',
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
