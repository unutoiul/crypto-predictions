import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Container,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import researchApi from '../services/research';
import { useJob, findActiveJob } from './research/useJob';
import { JobProgress, Swatch, XcorrTable } from './research/widgets';
import { ACCENT, AXIS, GRID, INK2, coinColors, intFmt, num, pValue } from './research/format';

const KIND = {
  lagged: { label: 'Reacts late', color: 'warning' },
  immediate: { label: 'Reacts at once', color: 'default' },
  mixed: { label: 'Mixed', color: 'default' },
};

/** Response of one coin to a one-standard-deviation leader shock, with its bootstrap band. */
function ImpulseChart({ symbol, horizon, response, lower, upper, color }) {
  const width = 260;
  const height = 150;
  const pad = { left: 38, right: 8, top: 10, bottom: 22 };
  const toBps = (v) => v * 1e4;
  const values = [...response, ...lower, ...upper].map(toBps);
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  const x = (i) => pad.left + ((width - pad.left - pad.right) * i) / (horizon.length - 1);
  const y = (v) => pad.top + (height - pad.top - pad.bottom) * (1 - (toBps(v) - lo) / span);
  const line = response.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const band = [
    ...upper.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`),
    ...lower.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).reverse(),
  ].join(' ');
  return (
    <Box>
      <Typography variant="subtitle2">{symbol}</Typography>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label={`Impulse response of ${symbol}`}>
        {[lo, hi].map((v) => (
          <text key={v} x={pad.left - 6} y={pad.top + (height - pad.top - pad.bottom) * (1 - (v - lo) / span) + 4}
            textAnchor="end" fontSize="10" fill={INK2}>
            {(Math.abs(v) < 0.05 ? 0 : v).toFixed(1)}
          </text>
        ))}
        <line x1={pad.left} x2={width - pad.right} y1={pad.top} y2={pad.top} stroke={GRID} />
        <line x1={pad.left} x2={width - pad.right} y1={y(0)} y2={y(0)} stroke={AXIS} />
        <polygon points={band} fill={color} opacity="0.12" />
        <polyline points={line} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {response.map((v, i) => (
          <g key={horizon[i]}>
            <circle cx={x(i)} cy={y(v)} r="3.5" fill={color} stroke="#ffffff" strokeWidth="1.5" />
            <circle cx={x(i)} cy={y(v)} r="12" fill="transparent">
              <title>
                {`${horizon[i]} min after the shock: ${toBps(v).toFixed(2)} bps (95% band ${toBps(lower[i]).toFixed(2)} to ${toBps(upper[i]).toFixed(2)})`}
              </title>
            </circle>
          </g>
        ))}
        {[0, Math.floor((horizon.length - 1) / 2), horizon.length - 1].map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor="middle" fontSize="10" fill={INK2}>
            {horizon[i]}
          </text>
        ))}
      </svg>
    </Box>
  );
}

function LagAnalysis({ onAddLog }) {
  const [regimes, setRegimes] = useState([]);
  const [regime, setRegime] = useState('');
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  useEffect(() => {
    researchApi
      .regimes()
      .then((data) => {
        setRegimes(data.regimes || []);
        const first = (data.regimes || []).find((r) => r.ready) || (data.regimes || [])[0];
        if (first) setRegime(first.name);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
    findActiveJob('analysis').then((id) => id && setJobId(id));
  }, []);

  const loadSaved = useCallback(async (name) => {
    setStats(null);
    if (!name) return;
    try {
      setStats(await researchApi.stats(name));
    } catch (e) {
      if (e.status !== 404) setError(e.message);
    }
  }, []);

  useEffect(() => {
    loadSaved(regime);
  }, [regime, loadSaved]);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed' && finished.result) {
      if (finished.result.regime?.name === regime) setStats(finished.result);
      log(`✅ Lag analysis finished for ${finished.result.regime?.name}`, 'success');
    } else if (finished.status === 'failed') {
      log(`❌ Lag analysis failed: ${finished.error}`, 'error');
    }
  });
  const busy = job && (job.status === 'queued' || job.status === 'running');
  const selected = regimes.find((r) => r.name === regime);

  const run = async () => {
    setError('');
    try {
      log(`Running lag analysis for ${regime}…`, 'info');
      const started = await researchApi.startAnalysis({ regime });
      setJobId(started.id);
    } catch (e) {
      setError(e.message);
    }
  };

  const colors = stats ? coinColors(stats.symbols) : {};

  return (
    <Container maxWidth="xl">
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>🔬 Lag Analysis</Typography>
        <Typography variant="body2" color="text.secondary">
          Does an altcoin react to Bitcoin in the same minute, or a minute later? Cross-correlation, Granger causality
          and impulse responses on one-minute returns.
        </Typography>
      </Box>

      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center' }}>
            <FormControl size="small" sx={{ minWidth: 300 }}>
              <InputLabel id="analysis-regime">Market regime</InputLabel>
              <Select labelId="analysis-regime" label="Market regime" value={regime} onChange={(e) => setRegime(e.target.value)}>
                {regimes.map((r) => (
                  <MenuItem key={r.name} value={r.name}>
                    {r.label} ({r.start} → {r.end}){r.ready ? '' : ' — data not downloaded'}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
            <Button variant="contained" startIcon={<PlayArrowIcon />} onClick={run} disabled={busy || !selected?.ready}>
              {busy ? 'Analysing…' : stats ? 'Run again' : 'Run analysis'}
            </Button>
            {loading && <CircularProgress size={22} />}
          </Box>
          {selected && !selected.ready && (
            <Alert severity="warning" sx={{ mt: 2 }}>
              The data for this regime is not stored yet ({selected.symbols_ready} of {selected.symbols_total} symbols).
              Download it in the Data Download tab first.
            </Alert>
          )}
          {error && (
            <Alert severity="error" sx={{ mt: 2 }} onClose={() => setError('')}>
              {error}
            </Alert>
          )}
          <JobProgress job={busy || job?.status === 'failed' ? job : null} />
        </CardContent>
      </Card>

      {!stats && !busy && !loading && selected?.ready && (
        <Alert severity="info">No analysis saved for this regime yet. Run it to see the results (takes about 15 seconds).</Alert>
      )}

      {stats && (
        <>
          <Card elevation={3} sx={{ mb: 3 }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>What the data says</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                {stats.regime?.label || stats.regime?.name}: {intFmt(stats.bars)} one-minute bars, leader {stats.leader}.
              </Typography>
              {stats.findings.map((finding) => (
                <Box key={finding.symbol} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.5 }}>
                  <Chip size="small" label={KIND[finding.kind]?.label || finding.kind} color={KIND[finding.kind]?.color || 'default'}
                    variant={finding.kind === 'lagged' ? 'filled' : 'outlined'} sx={{ minWidth: 112 }} />
                  <Typography variant="body2" color="text.primary">{finding.description}</Typography>
                </Box>
              ))}
              {stats.liquidity_test?.r !== null && stats.liquidity_test?.r !== undefined && (
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                  Liquidity and speed: across these {stats.liquidity_test.n} coins, trade count and same-minute
                  responsiveness correlate at r = {num(stats.liquidity_test.r)} (one-sided p = {pValue(stats.liquidity_test.p)}).
                  Coins that trade less react later.
                </Typography>
              )}
            </CardContent>
          </Card>

          <Card elevation={3} sx={{ mb: 3 }}>
            <CardContent>
              <Typography variant="h6">Cross-correlation with {stats.leader}</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                Correlation between the coin&apos;s one-minute return and {stats.leader}&apos;s return shifted by the lag.
                A negative lag means {stats.leader} moved first.
              </Typography>
              <XcorrTable stats={stats} />
            </CardContent>
          </Card>

          <Card elevation={3} sx={{ mb: 3 }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>Per coin</Typography>
              <TableContainer>
                <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
                  <TableHead>
                    <TableRow>
                      <TableCell><strong>Coin</strong></TableCell>
                      <TableCell align="right"><strong>Responsiveness (ISI)</strong></TableCell>
                      <TableCell align="right"><strong>Strongest lag</strong></TableCell>
                      <TableCell align="right"><strong>{stats.leader} → coin (F)</strong></TableCell>
                      <TableCell align="right"><strong>p</strong></TableCell>
                      <TableCell align="right"><strong>Coin → {stats.leader} (F)</strong></TableCell>
                      <TableCell align="right"><strong>p</strong></TableCell>
                      <TableCell align="right"><strong>Own-lag autocorr.</strong></TableCell>
                      <TableCell align="right"><strong>Est. half-spread (bps)</strong></TableCell>
                      <TableCell align="right"><strong>Minutes with no trade</strong></TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {stats.symbols.map((symbol) => {
                      const g = stats.granger[symbol];
                      return (
                        <TableRow key={symbol} hover>
                          <TableCell><Swatch color={colors[symbol]} />{symbol}</TableCell>
                          <TableCell align="right">{num(stats.isi[symbol], 3)}</TableCell>
                          <TableCell align="right">{stats.peak_lag[symbol]} min</TableCell>
                          <TableCell align="right">{num(g.leader_to_alt.f, 1)}</TableCell>
                          <TableCell align="right">{pValue(g.leader_to_alt.p)}</TableCell>
                          <TableCell align="right">{num(g.alt_to_leader.f, 2)}</TableCell>
                          <TableCell align="right">{pValue(g.alt_to_leader.p)}</TableCell>
                          <TableCell align="right">{num(stats.autocorr1[symbol], 3)}</TableCell>
                          <TableCell align="right">{num(stats.roll_half_spread_bps[symbol], 1)}</TableCell>
                          <TableCell align="right">{num(stats.zero_trade_pct[symbol], 1)}%</TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
                ISI = same-minute correlation minus the average correlation one to five minutes later; low values mean a
                delayed reaction. F-tests ask whether the previous minute of one series helps predict the other. A negative
                own-lag autocorrelation is the footprint of prices bouncing between bid and ask; the half-spread estimate is
                derived from it (Roll, 1984).
              </Typography>
            </CardContent>
          </Card>

          {stats.irf && (
            <Card elevation={3} sx={{ mb: 3 }}>
              <CardContent>
                <Typography variant="h6">Response to a {stats.irf.shock} shock</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                  Basis points of return in each of the following minutes after a one-standard-deviation move in{' '}
                  {stats.irf.shock} (VAR with {stats.var?.lags} lags; shaded band = 95% bootstrap interval,{' '}
                  {stats.irf.n_boot} replications). Each panel has its own scale.
                </Typography>
                <Grid container spacing={2}>
                  {stats.var.order.map((symbol) => (
                    <Grid item xs={12} sm={6} md={3} key={symbol}>
                      <ImpulseChart
                        symbol={symbol}
                        horizon={stats.irf.horizon}
                        response={stats.irf.response[symbol]}
                        lower={stats.irf.lower[symbol]}
                        upper={stats.irf.upper[symbol]}
                        color={ACCENT}
                      />
                    </Grid>
                  ))}
                </Grid>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </Container>
  );
}

export default LagAnalysis;
