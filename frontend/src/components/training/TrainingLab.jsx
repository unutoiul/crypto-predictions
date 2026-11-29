import { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Typography } from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import api from '../../services/api';
import { useJob, findActiveJob } from '../../hooks/useJob';
import { num } from '../../utils/format';
import JobProgress from '../common/JobProgress';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import BacktestForm from './BacktestForm';
import RunsTable from './RunsTable';
import RunResults from './RunResults';
import TrainedModels from './TrainedModels';

const DEFAULT_SETTINGS = {
  mode: 'regimes',
  selection: 'in_sample',
  featureSet: 'paper',
  withControls: true,
  selectedRegimes: [],
  wfStart: '2024-02-25',
  wfEnd: '2024-05-01',
};

/** Train the entry / hold models, pick thresholds in-sample, test out-of-sample, review the runs. */
function BacktestLab({ onAddLog }) {
  const [regimes, setRegimes] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [runs, setRuns] = useState([]);
  const [runId, setRunId] = useState('');
  const [results, setResults] = useState(null);
  const [models, setModels] = useState([]);
  const [loadingRun, setLoadingRun] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const updateSettings = (changes) => setSettings((current) => ({ ...current, ...changes }));

  const loadRuns = useCallback(async (selectId) => {
    try {
      const [runData, modelData] = await Promise.all([api.runs(), api.models()]);
      setRuns(runData.runs || []);
      setModels(modelData.models || []);
      setRunId((current) => selectId || current || (runData.runs && runData.runs[0] ? runData.runs[0].run_id : ''));
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    api
      .regimes()
      .then((data) => {
        setRegimes(data.regimes || []);
        const first = (data.regimes || []).find((r) => r.ready);
        if (first) updateSettings({ selectedRegimes: [first.name] });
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
    api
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
      log(`Run ${finished.result.run_id} finished`, 'success');
      loadRuns(finished.result.run_id);
    } else if (finished.status === 'failed') {
      log(`Run failed: ${finished.error}`, 'error');
    }
  });
  const busy = job && (job.status === 'queued' || job.status === 'running');
  const { mode, selection, featureSet, withControls, selectedRegimes, wfStart, wfEnd } = settings;
  const canStart = !busy && (mode === 'walk_forward' ? wfStart && wfEnd : selectedRegimes.length > 0);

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
      const started = await api.startBacktest(body);
      setJobId(started.id);
      log(`Started: ${started.title}`);
    } catch (e) {
      setError(e.message);
      log(e.message, 'error');
    }
  };

  const remove = async (id) => {
    try {
      await api.deleteRun(id);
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

  const runModels = models
    .filter((m) => m.run_id === runId)
    .map((m) => ({ coin: `${m.symbol} · ${m.regime}`, accuracy: m.entry_accuracy, type: `entry AUC ${num(m.entry_auc, 3)}` }));
  const csvFiles = Object.values(results?.files || {}).filter((name) => name.endsWith('.csv'));

  return (
    <>
      <SectionCard
        title="Train and backtest"
        subtitle="For each coin, two LightGBM classifiers learn from the previous minute's BTC and coin returns whether the next minute is worth entering or holding. Thresholds are chosen on the training period; the final week is kept aside as the test."
      >
        <BacktestForm value={settings} onChange={updateSettings} regimes={regimes} loading={loading} />
        <Button variant="contained" size="large" onClick={start} disabled={!canStart}
          startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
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
      </SectionCard>

      <SectionCard title="Runs">
        {runs.length === 0 ? (
          <Typography color="text.secondary">No runs yet. Start one above; a single regime takes under a minute.</Typography>
        ) : (
          <RunsTable runs={runs} selectedId={runId} onSelect={setRunId} onDelete={remove} busy={busy} />
        )}
      </SectionCard>

      {runId && (
        <SectionCard
          title={`Results: ${runId}`}
          actions={(
            <>
              <Button size="small" variant="outlined" startIcon={<OpenInNewIcon />} href={api.reportUrl(runId)}
                target="_blank" rel="noreferrer">
                HTML report
              </Button>
              {csvFiles.map((name) => (
                <Button key={name} size="small" href={api.fileUrl(runId, name)}>{name}</Button>
              ))}
            </>
          )}
        >
          {loadingRun && <Loading py={4} />}
          {!loadingRun && results && results.run_id === runId && <RunResults results={results} />}
        </SectionCard>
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
