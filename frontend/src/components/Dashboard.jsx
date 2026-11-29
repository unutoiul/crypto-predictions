import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  FormControl,
  Grid,
  InputLabel,
  LinearProgress,
  MenuItem,
  Select,
  Typography,
} from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import TrendingDownIcon from '@mui/icons-material/TrendingDown';
import RefreshIcon from '@mui/icons-material/Refresh';
import researchApi from '../services/research';
import { STATUS, pct, signColor, thr, utcDateTime } from './research/format';

const REFRESH_MS = 20000;

const ACTION = {
  enter: { label: 'Enter', color: 'primary', variant: 'filled', help: 'the entry model expects the next minute to clear the entry threshold' },
  hold: { label: 'Hold only', color: 'info', variant: 'outlined', help: 'keep an open position, but do not open a new one' },
  stay_out: { label: 'Stay out', color: 'default', variant: 'outlined', help: 'neither model expects the next minute to pay' },
};

const price = (value) => {
  if (value === null || value === undefined) return '–';
  const digits = value >= 100 ? 2 : value >= 1 ? 4 : 6;
  return `$${value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
};

function Probability({ label, value }) {
  return (
    <Box sx={{ mb: 1 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
        <Typography variant="caption" color="text.secondary">{label}</Typography>
        <Typography variant="caption" sx={{ color: 'text.primary', fontWeight: 600 }}>{pct(value, 0, false)}</Typography>
      </Box>
      <LinearProgress variant="determinate" value={(value || 0) * 100} color={value > 0.5 ? 'primary' : 'inherit'}
        sx={{ height: 6, borderRadius: 3, color: 'grey.400' }} />
    </Box>
  );
}

function SignalTile({ signal, leader }) {
  const ok = signal.status === 'ok' || signal.status === 'stale';
  const action = ACTION[signal.action];
  return (
    <Card elevation={3} sx={{ height: '100%' }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h6">{signal.symbol}</Typography>
          {ok && action ? (
            <Chip label={action.label} color={action.color} variant={action.variant} size="small" />
          ) : (
            <Chip label="No data" size="small" variant="outlined" />
          )}
        </Box>
        {ok ? (
          <>
            <Typography sx={{ fontSize: 20, fontWeight: 600, color: 'text.primary', mb: 1 }}>{price(signal.price)}</Typography>
            <Probability label="Entry model: next minute clears the entry threshold" value={signal.p_entry} />
            <Probability label="Hold model: next minute clears the hold threshold" value={signal.p_hold} />
            <Typography variant="caption" color="text.secondary" component="div">
              Last minute: {leader}{' '}
              <Box component="span" sx={{ color: signColor(signal.leader_return) }}>{pct(signal.leader_return, 3)}</Box>
              {' · '}{signal.symbol}{' '}
              <Box component="span" sx={{ color: signColor(signal.alt_return) }}>{pct(signal.alt_return, 3)}</Box>
              {' · '}{signal.last_bar_trades} trade{signal.last_bar_trades === 1 ? '' : 's'}
            </Typography>
            {action && (
              <Typography variant="caption" color="text.secondary" component="div">
                {action.label}: {action.help}.
              </Typography>
            )}
            {signal.status === 'stale' && (
              <Typography variant="caption" color="warning.main" component="div">{signal.note}</Typography>
            )}
          </>
        ) : (
          <Typography variant="body2" color="text.secondary">
            {signal.note || 'This pair is not available on Binance right now.'}
          </Typography>
        )}
      </CardContent>
    </Card>
  );
}

/** Live read-out of the trained models for the minute that is starting now (paper signals). */
function Dashboard({ connected, onOpenTraining }) {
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
    researchApi.runs().then((data) => setRuns(data.runs || [])).catch(() => setRuns([]));
  }, []);

  useEffect(() => {
    if (!source && sources.length > 0) setSource(sources[0].value);
  }, [sources, source]);

  const refresh = useCallback(async () => {
    const [runId, regime] = source ? source.split('|') : [undefined, undefined];
    try {
      const data = await researchApi.liveSignals(runId, regime);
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
  const verdict = active ? STATUS[active.regime.status] : null;

  return (
    <Box>
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>📊 Live Dashboard</Typography>
        <Typography variant="body2" color="text.secondary">
          What the trained models say about the minute that is starting now, from the latest closed one-minute bars on
          Binance. Paper signals only: nothing here places orders.
        </Typography>
      </Box>

      {!connected && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          The backend is not reachable at {researchApi.baseUrl}. Start it with <code>python main.py</code> in the backend folder.
        </Alert>
      )}

      {connected && noModels && (
        <Alert severity="info" sx={{ mb: 3 }}
          action={onOpenTraining && <Button color="inherit" size="small" onClick={onOpenTraining}>Open training</Button>}>
          No trained models yet. Download the research data, then run a backtest in the Training &amp; Backtest tab; the
          models it saves are read here.
        </Alert>
      )}

      {connected && !noModels && (
        <>
          <Card elevation={3} sx={{ mb: 3, borderLeft: 6,
            borderColor: leaderReturn > 0 ? 'primary.main' : leaderReturn < 0 ? 'secondary.main' : 'grey.400' }}>
            <CardContent>
              <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 2 }}>
                <Box>
                  <Typography variant="body2" color="text.secondary">{live?.leader || 'BTC'} / USDT, last closed minute</Typography>
                  <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
                    <Typography sx={{ fontSize: 40, fontWeight: 600, color: 'text.primary', lineHeight: 1.2 }}>
                      {price(live?.leader_price)}
                    </Typography>
                    {leaderReturn !== null && leaderReturn !== undefined && (
                      <Chip icon={leaderReturn >= 0 ? <TrendingUpIcon /> : <TrendingDownIcon />} label={pct(leaderReturn, 3)}
                        color={leaderReturn >= 0 ? 'primary' : 'secondary'} sx={{ fontWeight: 600 }} />
                    )}
                  </Box>
                  <Typography variant="caption" color="text.secondary">
                    Signals for the minute starting {utcDateTime(live?.as_of_ms)} · refreshes every {REFRESH_MS / 1000} s
                  </Typography>
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  {sources.length > 0 && (
                    <FormControl size="small" sx={{ minWidth: 320 }}>
                      <InputLabel id="model-source">Models from</InputLabel>
                      <Select labelId="model-source" label="Models from" value={source} onChange={(e) => setSource(e.target.value)}>
                        {sources.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}
                      </Select>
                    </FormControl>
                  )}
                  <Button variant="outlined" startIcon={<RefreshIcon />} onClick={refresh}>Refresh</Button>
                </Box>
              </Box>
            </CardContent>
          </Card>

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
          {loading && <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}><CircularProgress /></Box>}

          <Grid container spacing={3}>
            {(live?.signals || []).map((signal) => (
              <Grid item xs={12} sm={6} md={4} lg={3} key={signal.symbol}>
                <SignalTile signal={signal} leader={live.leader} />
              </Grid>
            ))}
          </Grid>
        </>
      )}
    </Box>
  );
}

export default Dashboard;
