import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  FormControl,
  FormControlLabel,
  IconButton,
  InputLabel,
  MenuItem,
  Select,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import DeleteIcon from '@mui/icons-material/Delete';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import researchApi from '../services/research';
import { useJob, findActiveJob } from './research/useJob';
import { Delta, JobProgress } from './research/widgets';
import { STATUS, num, thr } from './research/format';
import RunResults from './RunResults';
import TrainedModels from './TrainedModels';

/** Train the entry / hold models, pick thresholds in-sample, test out-of-sample, review the runs. */
function BacktestLab({ onAddLog }) {
  const [regimes, setRegimes] = useState([]);
  const [selectedRegimes, setSelectedRegimes] = useState([]);
  const [mode, setMode] = useState('regimes');
  const [wfStart, setWfStart] = useState('2024-02-25');
  const [wfEnd, setWfEnd] = useState('2024-05-01');
  const [selection, setSelection] = useState('in_sample');
  const [featureSet, setFeatureSet] = useState('paper');
  const [withControls, setWithControls] = useState(true);
  const [runs, setRuns] = useState([]);
  const [runId, setRunId] = useState('');
  const [results, setResults] = useState(null);
  const [models, setModels] = useState([]);
  const [loadingRun, setLoadingRun] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  const loadRuns = useCallback(async (selectId) => {
    try {
      const [runData, modelData] = await Promise.all([researchApi.runs(), researchApi.models()]);
      setRuns(runData.runs || []);
      setModels(modelData.models || []);
      setRunId((current) => selectId || current || (runData.runs && runData.runs[0] ? runData.runs[0].run_id : ''));
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    researchApi
      .regimes()
      .then((data) => {
        setRegimes(data.regimes || []);
        const first = (data.regimes || []).find((r) => r.ready);
        if (first) setSelectedRegimes([first.name]);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
    loadRuns();
    findActiveJob('backtest').then((id) => id && setJobId(id));
  }, [loadRuns]);

  useEffect(() => {
    if (!runId) {
      setResults(null);
      return;
    }
    let cancelled = false;
    setLoadingRun(true);
    researchApi
      .run(runId)
      .then((data) => !cancelled && setResults(data))
      .catch((e) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setLoadingRun(false));
    return () => {
      cancelled = true;
    };
  }, [runId]);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed' && finished.result) {
      log(`✅ Run ${finished.result.run_id} finished`, 'success');
      loadRuns(finished.result.run_id);
    } else if (finished.status === 'failed') {
      log(`❌ Run failed: ${finished.error}`, 'error');
    }
  });
  const busy = job && (job.status === 'queued' || job.status === 'running');

  const toggleRegime = (name) =>
    setSelectedRegimes((prev) => (prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name]));

  const start = async () => {
    setError('');
    const body = { mode, selection, feature_set: featureSet };
    if (!withControls) body.controls = [];
    if (mode === 'walk_forward') {
      body.start = wfStart;
      body.end = wfEnd;
    } else {
      body.regimes = regimes.map((r) => r.name).filter((name) => selectedRegimes.includes(name));
    }
    try {
      const started = await researchApi.startBacktest(body);
      setJobId(started.id);
      log(`🎓 Started: ${started.title}`, 'info');
    } catch (e) {
      setError(e.message);
      log(`❌ ${e.message}`, 'error');
    }
  };

  const remove = async (id) => {
    try {
      await researchApi.deleteRun(id);
      log(`Deleted run ${id}`, 'success');
      if (id === runId) {
        setRunId('');
        setResults(null);
      }
      loadRuns();
    } catch (e) {
      setError(e.message);
    }
  };

  const canStart = !busy && (mode === 'walk_forward' ? wfStart && wfEnd : selectedRegimes.length > 0);
  const runModels = models
    .filter((m) => m.run_id === runId)
    .map((m) => ({ coin: `${m.symbol} · ${m.regime}`, accuracy: m.entry_accuracy, type: `entry AUC ${num(m.entry_auc, 3)}` }));

  return (
    <>
      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Typography variant="h6">🎯 Train and backtest</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            For each coin, two LightGBM classifiers learn from the previous minute&apos;s BTC and coin returns whether the
            next minute is worth entering or holding. Thresholds are chosen on the training period; the final week is
            kept aside as the test.
          </Typography>

          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center', mb: 2 }}>
            <ToggleButtonGroup size="small" exclusive value={mode} onChange={(e, value) => value && setMode(value)}>
              <ToggleButton value="regimes">Market regimes</ToggleButton>
              <ToggleButton value="walk_forward">Walk-forward</ToggleButton>
            </ToggleButtonGroup>
            <FormControl size="small" sx={{ minWidth: 230 }}>
              <InputLabel id="selection-mode">Threshold selection</InputLabel>
              <Select labelId="selection-mode" label="Threshold selection" value={selection} onChange={(e) => setSelection(e.target.value)}>
                <MenuItem value="in_sample">On the training data (paper)</MenuItem>
                <MenuItem value="validation">On a held-out validation slice</MenuItem>
              </Select>
            </FormControl>
            <FormControl size="small" sx={{ minWidth: 230 }}>
              <InputLabel id="feature-set">Model inputs</InputLabel>
              <Select labelId="feature-set" label="Model inputs" value={featureSet} onChange={(e) => setFeatureSet(e.target.value)}>
                <MenuItem value="paper">Two lagged returns (paper)</MenuItem>
                <MenuItem value="extended">Extended (more lags, volatility, trades)</MenuItem>
              </Select>
            </FormControl>
            <Tooltip title="Repeat the procedure with the BTC signal shuffled, random labels, the coin's own return only, and ETH as leader" arrow>
              <FormControlLabel
                control={<Checkbox checked={withControls} onChange={(e) => setWithControls(e.target.checked)} size="small" />}
                label="Run controls"
              />
            </Tooltip>
          </Box>

          {mode === 'regimes' ? (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2 }}>
              {loading && <CircularProgress size={22} />}
              {regimes.map((regime) => (
                <Tooltip key={regime.name} arrow
                  title={regime.ready ? `${regime.start} → ${regime.end}` : 'Data not downloaded yet (Data Download tab)'}>
                  <span>
                    <Chip
                      label={regime.label}
                      onClick={() => toggleRegime(regime.name)}
                      disabled={!regime.ready}
                      color={selectedRegimes.includes(regime.name) ? 'primary' : 'default'}
                      variant={selectedRegimes.includes(regime.name) ? 'filled' : 'outlined'}
                    />
                  </span>
                </Tooltip>
              ))}
            </Box>
          ) : (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2, alignItems: 'center' }}>
              <TextField size="small" type="date" label="From" value={wfStart} onChange={(e) => setWfStart(e.target.value)} InputLabelProps={{ shrink: true }} />
              <TextField size="small" type="date" label="To" value={wfEnd} onChange={(e) => setWfEnd(e.target.value)} InputLabelProps={{ shrink: true }} />
              <Typography variant="body2" color="text.secondary">
                Rolling folds: train 21 days, test the next 7, move on by 7. Needs downloaded data for the whole range.
              </Typography>
            </Box>
          )}

          <Button variant="contained" size="large" startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}
            onClick={start} disabled={!canStart}>
            {busy ? 'Running…' : 'Start'}
          </Button>
          {mode === 'regimes' && !loading && regimes.length > 0 && regimes.every((r) => !r.ready) && (
            <Alert severity="warning" sx={{ mt: 2 }}>
              No research data is stored yet. Open the Data Download tab and download the research data sets first.
            </Alert>
          )}
          {error && (
            <Alert severity="error" sx={{ mt: 2 }} onClose={() => setError('')}>
              {error}
            </Alert>
          )}
          <JobProgress job={job} />
        </CardContent>
      </Card>

      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Typography variant="h6" gutterBottom>📚 Runs</Typography>
          {runs.length === 0 ? (
            <Typography color="text.secondary">No runs yet. Start one above; a single regime takes under a minute.</Typography>
          ) : (
            <TableContainer sx={{ maxHeight: 320 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell><strong>Run</strong></TableCell>
                    <TableCell><strong>Scope and verdict</strong></TableCell>
                    <TableCell align="right"><strong>Lag, paper fills</strong></TableCell>
                    <TableCell align="right"><strong>Lag, realistic fills</strong></TableCell>
                    <TableCell align="right"><strong>Buy-and-hold</strong></TableCell>
                    <TableCell align="right"><strong>Actions</strong></TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {runs.map((run) => {
                    const rows = run.walk_forward
                      ? [{ key: 'wf', label: `Walk-forward ${run.walk_forward.start} → ${run.walk_forward.end}`,
                          status: run.walk_forward.status, paper: run.walk_forward.mean_oos_return,
                          realistic: run.walk_forward.mean_realistic_return ?? null, bh: run.walk_forward.mean_bh_return }]
                      : run.regimes.map((r) => ({ key: r.name, label: r.label, status: r.status, paper: r.paper_return,
                          realistic: r.realistic_return, bh: r.bh_return, entry: r.entry, hold: r.hold }));
                    return (
                      <TableRow key={run.run_id} hover selected={run.run_id === runId} onClick={() => setRunId(run.run_id)}
                        sx={{ cursor: 'pointer', verticalAlign: 'top' }}>
                        <TableCell>
                          <Typography variant="body2" sx={{ color: 'text.primary', fontWeight: run.run_id === runId ? 600 : 400 }}>
                            {run.run_id}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {(run.created_at || '').slice(0, 16).replace('T', ' ')} UTC · {run.selection === 'validation' ? 'validation' : 'in-sample'} · {run.feature_set}
                          </Typography>
                        </TableCell>
                        <TableCell>
                          {rows.map((row) => (
                            <Box key={row.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, minHeight: 26 }}>
                              <Typography variant="body2" sx={{ color: 'text.primary' }}>{row.label}</Typography>
                              {row.status && STATUS[row.status] && (
                                <Chip size="small" variant="outlined" color={STATUS[row.status].severity} label={STATUS[row.status].label} />
                              )}
                              {row.entry !== undefined && (
                                <Typography variant="caption" color="text.secondary">{thr(row.entry)} / {thr(row.hold)}</Typography>
                              )}
                            </Box>
                          ))}
                        </TableCell>
                        <TableCell align="right">{rows.map((row) => <Box key={row.key} sx={{ minHeight: 26 }}><Delta value={row.paper} /></Box>)}</TableCell>
                        <TableCell align="right">{rows.map((row) => <Box key={row.key} sx={{ minHeight: 26 }}>{row.realistic === null ? '–' : <Delta value={row.realistic} />}</Box>)}</TableCell>
                        <TableCell align="right">{rows.map((row) => <Box key={row.key} sx={{ minHeight: 26 }}><Delta value={row.bh} /></Box>)}</TableCell>
                        <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                          <Tooltip title="Open the full HTML report" arrow>
                            <IconButton size="small" component="a" href={researchApi.reportUrl(run.run_id)} target="_blank" rel="noreferrer"
                              onClick={(e) => e.stopPropagation()} aria-label={`Open report of ${run.run_id}`}>
                              <OpenInNewIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Delete this run and its models" arrow>
                            <span>
                              <IconButton size="small" color="error" disabled={busy} aria-label={`Delete run ${run.run_id}`}
                                onClick={(e) => { e.stopPropagation(); remove(run.run_id); }}>
                                <DeleteIcon fontSize="small" />
                              </IconButton>
                            </span>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </CardContent>
      </Card>

      {runId && (
        <Card elevation={3} sx={{ mb: 3 }}>
          <CardContent>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 1, mb: 1 }}>
              <Typography variant="h6">📈 Results: {runId}</Typography>
              <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <Button size="small" variant="outlined" startIcon={<OpenInNewIcon />} href={researchApi.reportUrl(runId)} target="_blank" rel="noreferrer">
                  HTML report
                </Button>
                {(results?.files ? Object.values(results.files) : []).filter((name) => name.endsWith('.csv')).map((name) => (
                  <Button key={name} size="small" href={researchApi.fileUrl(runId, name)}>{name}</Button>
                ))}
              </Box>
            </Box>
            {loadingRun && <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}><CircularProgress /></Box>}
            {!loadingRun && results && results.run_id === runId && <RunResults results={results} />}
          </CardContent>
        </Card>
      )}

      {runId && runModels.length > 0 && (
        <Box sx={{ mb: 3 }}>
          <TrainedModels models={runModels} />
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
            Accuracy of the entry classifier on the test week. A model that always answers &quot;no&quot; already scores
            the share of minutes that are not worth entering, so judge by the AUC (0.5 = no information). The Live
            Dashboard reads these models.
          </Typography>
        </Box>
      )}
    </>
  );
}

export default BacktestLab;
