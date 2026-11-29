import { memo } from 'react';
import { Box, Chip, Grid, Paper, Typography } from '@mui/material';
import { impactOptions } from '../../theme/charts';
import { countdown, pct } from '../../utils/format';
import { TF_NAME, quote } from '../../utils/pipeline';
import Chart from '../common/Chart';

const STATE = {
  up: { label: 'Impact: jump', color: 'primary' },
  down: { label: 'Impact: drop', color: 'error' },
  quiet: { label: 'Quiet', color: 'default' },
};

/**
 * Bitcoin against the impact threshold, one tile per timeframe: the bar that just closed, the
 * bars before it, and when the next one closes. A signal can only appear on an impact.
 */
function ImpactMonitor({ timeframes, leader, now }) {
  const names = Object.keys(timeframes);
  return (
    <Grid container spacing={2} sx={{ mb: 3 }}>
      {names.map((tf) => {
        const seen = timeframes[tf];
        const state = STATE[seen.impact || 'quiet'];
        const score = seen.score;
        return (
          <Grid item xs={12} sm={6} lg={12 / Math.min(names.length, 4)} key={tf}>
            <Paper variant="outlined" sx={{ p: 1.5, height: '100%' }}>
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                <Typography variant="subtitle2">{leader}, {TF_NAME[tf]} bars</Typography>
                <Chip size="small" label={state.label} color={state.color} variant={seen.impact ? 'filled' : 'outlined'} />
              </Box>
              <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, mt: 0.5 }}>
                <Typography sx={{ fontSize: 22, fontWeight: 600, lineHeight: 1.3 }}>
                  {score === null ? '–' : `${score > 0 ? '+' : ''}${score.toFixed(1)}×`}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  its usual move ({pct(seen.move, 2)}); an impact starts at {seen.threshold}×
                </Typography>
              </Box>
              <Chart options={impactOptions({ points: seen.recent, threshold: seen.threshold })} />
              <Typography variant="caption" color="text.secondary" component="div">
                {quote(seen.price)} · next bar closes in {countdown(seen.next_close_ms, now)}
              </Typography>
            </Paper>
          </Grid>
        );
      })}
    </Grid>
  );
}

export default memo(ImpactMonitor);
