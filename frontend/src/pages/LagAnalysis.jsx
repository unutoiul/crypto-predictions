import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  TableCell,
  TableRow,
  Typography,
} from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import api from '../services/api';
import { useJob, findActiveJob } from '../hooks/useJob';
import { coinColors } from '../theme/charts';
import { intFmt, num, pValue } from '../utils/format';
import { explain } from '../utils/termHelp';
import DataTable from '../components/common/DataTable';
import JobProgress from '../components/common/JobProgress';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import { Swatch } from '../components/common/values';
import XcorrTable from '../components/analysis/XcorrTable';
import ImpulseChart from '../components/analysis/ImpulseChart';
import CorrelationExplorer from '../components/analysis/CorrelationExplorer';

const KIND = {
  lagged: { label: 'Reacts late', color: 'warning' },
  immediate: { label: 'Reacts at once', color: 'default' },
  mixed: { label: 'Mixed', color: 'default' },
};

function predictionColumns(from, to) {
  const source = from === 'coin' ? 'the coin' : from;
  const target = to === 'coin' ? 'the coin' : to;
  return [
    { label: `${from === 'coin' ? 'Coin' : from} → ${to} (F)`, align: 'right', help: explain(
      `Checks whether adding ${source}’s last move helps predict ${target}’s next move.`,
      'In the same test, an F score of 10 shows more improvement than a score of 1.') },
    { label: `p (${from} → ${to})`, align: 'right', help: explain(
      `How surprising this result would be if ${source}’s past moves gave no extra clue about ${target}.`,
      'A value of 0.01 means a result this strong or stronger would occur about 1 time in 100 under that assumption.') },
  ];
}

function LagAnalysis({ onAddLog, onOpenData }) {
  const [regimes, setRegimes] = useState([]);
  const [regime, setRegime] = useState('');
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  useEffect(() => {
    api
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
      setStats(await api.stats(name));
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
      log(`Lag analysis finished for ${finished.result.regime?.name}`, 'success');
    } else if (finished.status === 'failed') {
      log(`Lag analysis failed: ${finished.error}`, 'error');
    }
  });
  const busy = job && (job.status === 'queued' || job.status === 'running');
  const selected = regimes.find((r) => r.name === regime);

  const run = async () => {
    setError('');
    try {
      log(`Running lag analysis for ${regime}…`, 'info');
      const started = await api.startAnalysis({ regime });
      setJobId(started.id);
    } catch (e) {
      setError(e.message);
    }
  };

  const colors = stats ? coinColors(stats.symbols) : {};

  return (
    <>
      <PageHeader title="Lag Analysis">
        Choose a downloaded market period and select <strong>Run analysis</strong> to see which coins tended to move
        after Bitcoin. This step is optional. You can go straight to <strong>Training</strong> with your downloaded data.
      </PageHeader>

      <SectionCard>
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
          <Alert severity="warning" sx={{ mt: 2 }}
            action={onOpenData && <Button color="inherit" size="small" onClick={onOpenData}>Open Data</Button>}>
            The data for this regime is not stored yet ({selected.symbols_ready} of {selected.symbols_total} symbols).
            Download it in the Data view of this tab first.
          </Alert>
        )}
        {error && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => setError('')}>
            {error}
          </Alert>
        )}
        <JobProgress job={busy || job?.status === 'failed' ? job : null} />
      </SectionCard>

      {!stats && !busy && !loading && selected?.ready && (
        <Alert severity="info">No analysis saved for this regime yet. Run it to see the results (takes about 15 seconds).</Alert>
      )}

      {stats && (
        <>
          <SectionCard
            title="What the data says"
            subtitle={`${stats.regime?.label || stats.regime?.name}: ${intFmt(stats.bars)} one-minute bars, leader ${stats.leader}.`}
          >
            {stats.findings.map((finding) => (
              <Box key={finding.symbol} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.5 }}>
                <Chip size="small" label={KIND[finding.kind]?.label || finding.kind} color={KIND[finding.kind]?.color || 'default'}
                  variant={finding.kind === 'lagged' ? 'filled' : 'outlined'} sx={{ minWidth: 112 }} />
                <Typography variant="body2">{finding.description}</Typography>
              </Box>
            ))}
            {stats.liquidity_test?.r !== null && stats.liquidity_test?.r !== undefined && (
              <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                Liquidity and speed: across these {stats.liquidity_test.n} coins, trade count and same-minute
                responsiveness correlate at r = {num(stats.liquidity_test.r)} (one-sided p = {pValue(stats.liquidity_test.p)}).
                Coins that trade less react later.
              </Typography>
            )}
          </SectionCard>

          <SectionCard
            title={`Cross-correlation with ${stats.leader}`}
            subtitle={`Correlation between the coin's one-minute return and ${stats.leader}'s return shifted by the lag. A negative lag means ${stats.leader} moved first.`}
          >
            <XcorrTable stats={stats} />
          </SectionCard>

          <SectionCard title="Per coin">
            <DataTable
              columns={[
                'Coin', 'Responsiveness (ISI)', 'Strongest lag', ...predictionColumns(stats.leader, 'coin'),
                ...predictionColumns('coin', stats.leader), 'Own-lag autocorr.', 'Est. half-spread (bps)',
                'Minutes with no trade',
              ]}
            >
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
            </DataTable>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
              ISI = same-minute correlation minus the average correlation one to five minutes later; low values mean a
              delayed reaction. F-tests ask whether the previous minute of one series helps predict the other. A negative
              own-lag autocorrelation is the footprint of prices bouncing between bid and ask; the half-spread estimate is
              derived from it (Roll, 1984).
            </Typography>
          </SectionCard>

          {stats.irf && (
            <SectionCard
              title={`Response to a ${stats.irf.shock} shock`}
              subtitle={`Basis points of return in each of the following minutes after a one-standard-deviation move in ${stats.irf.shock} (VAR with ${stats.var?.lags} lags; shaded band = 95% bootstrap interval, ${stats.irf.n_boot} replications). Each panel has its own scale.`}
            >
              <Grid container spacing={2}>
                {stats.var.order.map((symbol) => (
                  <Grid item xs={12} sm={6} md={3} key={symbol}>
                    <ImpulseChart
                      symbol={symbol}
                      horizon={stats.irf.horizon}
                      response={stats.irf.response[symbol]}
                      lower={stats.irf.lower[symbol]}
                      upper={stats.irf.upper[symbol]}
                    />
                  </Grid>
                ))}
              </Grid>
            </SectionCard>
          )}
        </>
      )}

      <CorrelationExplorer onAddLog={onAddLog} />
    </>
  );
}

export default LagAnalysis;
