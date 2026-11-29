import { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Box, Button, Chip, FormControl, Grid, InputLabel, MenuItem, Select, Typography } from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import RefreshIcon from '@mui/icons-material/Refresh';
import api from '../../services/api';
import { pct, price, thr, utcDateTime } from '../../utils/format';
import { STATUS } from '../../utils/status';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import SignalTile from '../dashboard/SignalTile';

const REFRESH_MS = 20000;

const directionColor = (value) => {
  if (value > 0) return 'success.main';
  if (value < 0) return 'error.main';
  return 'divider';
};

/**
 * The paper's one-minute strategy read live: what the entry and hold models of a trained run say
 * about the minute that is starting now. A monitor of the lead-lag effect, not trade signals.
 */
function MinuteSignals({ connected, onOpenTraining }) {
  const [runs, setRuns] = useState([]);
  const [source, setSource] = useState('');
  const [live, setLive] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [noModels, setNoModels] = useState(false);

  const sources = useMemo(
    () => runs.flatMap((run) => run.regimes.filter((r) => r.has_models).map((r) => ({
      value: `${run.run_id}|${r.name}`, run, regime: r, label: `${r.label} — ${run.run_id}`,
    }))),
    [runs]
  );
  const active = sources.find((s) => s.value === source) || null;

  useEffect(() => {
    api.runs().then((data) => setRuns(data.runs || [])).catch(() => setRuns([]));
  }, []);

  useEffect(() => {
    if (!source && sources.length > 0) setSource(sources[0].value);
  }, [sources, source]);

  const refresh = useCallback(async () => {
    const [runId, regime] = source ? source.split('|') : [undefined, undefined];
    try {
      const data = await api.liveSignals(runId, regime);
      setLive(data);
      setError(data.error || '');
      setNoModels(false);
    } catch (e) {
      if (e.status === 404) {
        setNoModels(true);
        setError('');
      } else {
        setError(e.message);
      }
    } finally {
      setLoading(false);
    }
  }, [source]);

  useEffect(() => {
    if (!connected) return undefined;
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh, connected]);

  const leaderReturn = live?.leader_return;
  const hasLeaderReturn = leaderReturn !== null && leaderReturn !== undefined;
  const verdict = active ? STATUS[active.regime.status] : null;

  if (!connected) {
    return <Alert severity="warning">The backend is not reachable at {api.baseUrl}.</Alert>;
  }
  if (noModels) {
    return (
      <Alert severity="info"
        action={onOpenTraining && <Button color="inherit" size="small" onClick={onOpenTraining}>Open training</Button>}>
        No trained one-minute models yet. Download the research data sets, then start a run under Training in this
        tab; the models it saves are read here.
      </Alert>
    );
  }

  return (
    <>
      <SectionCard sx={{ borderLeft: 6, borderColor: directionColor(leaderReturn) }}>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 2 }}>
          <Box>
            <Typography variant="body2" color="text.secondary">{live?.leader || 'BTC'} / USDT, last closed minute</Typography>
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
              <Typography sx={{ fontSize: 40, fontWeight: 600, lineHeight: 1.2 }}>{price(live?.leader_price)}</Typography>
              {hasLeaderReturn && (
                <Chip icon={leaderReturn >= 0 ? <TrendingUpIcon /> : <TrendingDownIcon />} label={pct(leaderReturn, 3)}
                  color={leaderReturn >= 0 ? 'success' : 'error'} sx={{ fontWeight: 600 }} />
              )}
            </Box>
            <Typography variant="caption" color="text.secondary">
              Signals for the minute starting {utcDateTime(live?.as_of_ms)} · refreshes every {REFRESH_MS / 1000} s
            </Typography>
          </Box>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, minWidth: 0, maxWidth: '100%' }}>
            {sources.length > 0 && (
              <FormControl size="small" sx={{ minWidth: { xs: 0, sm: 320 }, width: { xs: '100%', sm: 'auto' }, maxWidth: { xs: '100%', sm: 520 } }}>
                <InputLabel id="model-source">Models from</InputLabel>
                <Select labelId="model-source" label="Models from" value={source} onChange={(e) => setSource(e.target.value)}>
                  {sources.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}
                </Select>
              </FormControl>
            )}
            <Button variant="outlined" startIcon={<RefreshIcon />} onClick={refresh}>Refresh</Button>
          </Box>
        </Box>
      </SectionCard>

      {active && verdict && active.regime.status !== 'survives' && (
        <Alert severity={verdict.severity} sx={{ mb: 3 }}>
          In the backtest these models were trained in ({active.regime.label}), the result was “{verdict.label}”:{' '}
          {pct(active.regime.paper_return)} with the paper&apos;s fill assumption, but{' '}
          {pct(active.regime.realistic_return)} with fills at the next bar&apos;s open plus the estimated spread
          (buy-and-hold {pct(active.regime.bh_return)}). Read these signals as a monitor of the lead-lag effect, not as
          trade recommendations. Thresholds: entry {thr(active.regime.entry)}, hold {thr(active.regime.hold)}.
        </Alert>
      )}

      {error && <Alert severity="error" sx={{ mb: 3 }}>{error}</Alert>}
      {loading && <Loading py={4} />}

      <Grid container spacing={3}>
        {(live?.signals || []).map((signal) => (
          <Grid item xs={12} sm={6} md={4} lg={3} key={signal.symbol}>
            <SignalTile signal={signal} leader={live.leader} />
          </Grid>
        ))}
      </Grid>
    </>
  );
}

export default MinuteSignals;
