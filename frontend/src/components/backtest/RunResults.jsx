import { Alert, Box, Card, Chip, Tab, Tabs, Typography } from '@mui/material';
import { STATUS } from '../../utils/status';
import RegimeResult from './RegimeResult';
import RegimesOverview from './RegimesOverview';
import WalkForwardResult from './WalkForwardResult';

/** Backtest of one run: the walk-forward view, or an overview and one tab per market regime. */
function RunResults({ results, regime, onSelectRegime }) {
  const names = Object.keys(results.regimes || {});
  const disclaimer = (
    <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
      {results.disclaimer}
    </Typography>
  );

  if (results.walk_forward) {
    return (
      <>
        <WalkForwardResult wf={results.walk_forward} config={results.config} />
        {disclaimer}
      </>
    );
  }
  if (names.length === 0) {
    return <Alert severity="info">This run has no results.</Alert>;
  }
  const current = names.includes(regime) ? regime : names[0];
  return (
    <>
      {names.length > 1 && <RegimesOverview results={results} names={names} />}
      {names.length > 1 && (
        <Card sx={{ mb: 3 }}>
          <Tabs value={current} onChange={(event, name) => onSelectRegime(name)} variant="scrollable" aria-label="Market regime">
            {names.map((name) => {
              const status = STATUS[results.regimes[name].assessment?.status];
              return (
                <Tab key={name} value={name} sx={{ textTransform: 'none' }} label={
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    {results.regimes[name].regime.label}
                    {status && <Chip size="small" label={status.label} color={status.severity} variant="outlined" />}
                  </Box>
                } />
              );
            })}
          </Tabs>
        </Card>
      )}
      <RegimeResult key={current} result={results.regimes[current]} config={results.config} />
      {disclaimer}
    </>
  );
}

export default RunResults;
