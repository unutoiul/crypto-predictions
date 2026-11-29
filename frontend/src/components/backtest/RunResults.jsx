import { useState } from 'react';
import { Alert, Box, Chip, Tab, Tabs, Typography } from '@mui/material';
import { STATUS } from '../../utils/status';
import RegimeResult from './RegimeResult';
import WalkForwardResult from './WalkForwardResult';

/** Full results of one run: one tab per market regime, or the walk-forward view. */
function RunResults({ results }) {
  const names = Object.keys(results.regimes || {});
  const [selected, setSelected] = useState(0);
  const index = Math.min(selected, Math.max(names.length - 1, 0));

  if (results.walk_forward) {
    return <WalkForwardResult wf={results.walk_forward} />;
  }
  if (names.length === 0) {
    return <Alert severity="info">This run has no results.</Alert>;
  }
  const current = results.regimes[names[index]];
  return (
    <Box>
      {names.length > 1 && (
        <Tabs value={index} onChange={(event, value) => setSelected(value)} variant="scrollable" sx={{ mb: 2 }}>
          {names.map((name) => {
            const status = STATUS[results.regimes[name].assessment?.status];
            return (
              <Tab key={name} label={
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  {results.regimes[name].regime.label}
                  {status && <Chip size="small" label={status.label} color={status.severity} variant="outlined" />}
                </Box>
              } />
            );
          })}
        </Tabs>
      )}
      {names.length === 1 && (
        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>{current.regime.label}</Typography>
      )}
      <RegimeResult key={names[index]} result={current} config={results.config} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 2 }}>
        {results.disclaimer}
      </Typography>
    </Box>
  );
}

export default RunResults;
