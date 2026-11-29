import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Typography,
} from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import RefreshIcon from '@mui/icons-material/Refresh';
import api from '../services/api';
import { pct, price, thr, utcDateTime } from '../utils/format';
import { STATUS } from '../utils/status';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import SignalTile from '../components/dashboard/SignalTile';
import TradeDesk from '../components/desk/TradeDesk';

const REFRESH_MS = 20000;

const directionColor = (value) => {
  if (value > 0) return 'success.main';
  if (value < 0) return 'error.main';
  return 'divider';
};

/** Live read-out of the trained models for the minute that is starting now (paper signals). */
function LiveDashboard({ connected, onOpenTraining }) {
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

  return (
    <>
      <PageHeader title="Live Dashboard">
        Three checks before a trade: whether any forecast has a <strong>tested edge</strong>, whether the market is
        helping, and whether an event is about to move prices. Below them, the one-minute signals of the trained run
        chosen under <strong>Models from</strong>. Everything here is analysis: nothing places orders.
      </PageHeader>

      {!connected && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          The backend is not reachable at {api.baseUrl}. Start it with <code>python main.py</code> in the backend folder.
        </Alert>
      )}

      <TradeDesk connected={connected} />

      {connected && (
        <Typography variant="h6" component="h2" sx={{ mt: 1, mb: 0.5 }}>One-minute lag signals</Typography>
      )}
      {connected && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          The paper&apos;s strategy, read live: what the entry and hold models of a trained run say about the minute
          that is starting. The Backtest tab shows why these are a monitor of the lead-lag effect and not trade signals.
        </Typography>
      )}

      {connected && noModels && (
        <Alert severity="info" sx={{ mb: 3 }}
          action={onOpenTraining && <Button color="inherit" size="small" onClick={onOpenTraining}>Open training</Button>}>
          No trained models yet. Download the research data, then start a run in the Training tab; the
          models it saves are read here.
        </Alert>
      )}

      {connected && !noModels && (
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
      )}
    </>
  );
}

export default LiveDashboard;
