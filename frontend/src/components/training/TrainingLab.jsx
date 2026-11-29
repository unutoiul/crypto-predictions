import { useEffect, useState } from 'react';
import { Alert, Button, CircularProgress, Typography } from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import api from '../../services/api';
import { useJob, findActiveJob } from '../../hooks/useJob';
import { useRuns } from '../../hooks/useRuns';
import JobProgress from '../common/JobProgress';
import SectionCard from '../common/SectionCard';
import RunForm from './RunForm';
import RunsTable from './RunsTable';

const DEFAULT_SETTINGS = {
  mode: 'regimes',
  selection: 'in_sample',
  featureSet: 'paper',
  withControls: true,
  selectedRegimes: [],
  wfStart: '2024-02-25',
  wfEnd: '2024-05-01',
};

/** Start a run (train the models, pick thresholds, backtest) and choose which saved run to look at. */
function TrainingLab({ onAddLog, onOpenData }) {
  const { runs, listed, runId, select, reload, remove, error: runsError, clearError } = useRuns();
  const [regimes, setRegimes] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const updateSettings = (changes) => setSettings((current) => ({ ...current, ...changes }));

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
    findActiveJob('backtest').then((id) => id && setJobId(id));
  }, []);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed' && finished.result) {
      log(`Run ${finished.result.run_id} finished`, 'success');
      reload(finished.result.run_id);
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

  const deleteRun = async (id) => {
    try {
      await remove(id);
      log(`Deleted run ${id}`, 'success');
    } catch (e) {
      setError(e.message);
    }
  };

  const problem = error || runsError;
  return (
    <>
      <SectionCard
        title="Train the models"
        subtitle="For each coin, two LightGBM classifiers learn from the previous minute's BTC and coin returns whether the next minute is worth entering or holding. Thresholds are chosen on the training period; the final week is kept aside and backtested as soon as training ends."
      >
        <RunForm value={settings} onChange={updateSettings} regimes={regimes} loading={loading} />
        <Button variant="contained" size="large" onClick={start} disabled={!canStart}
          startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
          {busy ? 'Running…' : 'Start'}
        </Button>
        {mode === 'regimes' && !loading && regimes.length > 0 && regimes.every((r) => !r.ready) && (
          <Alert severity="warning" sx={{ mt: 2 }}
            action={onOpenData && <Button color="inherit" size="small" onClick={onOpenData}>Open Data</Button>}>
            No research data is stored yet. Download the research data sets in the Data view of this tab first.
          </Alert>
        )}
        {problem && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => { setError(''); clearError(); }}>
            {problem}
          </Alert>
        )}
        <JobProgress job={job} />
      </SectionCard>

      <SectionCard
        title="Runs"
        subtitle="Every run keeps its models and its backtest. Select one to see what its models learned below, and what trading on them returned in the Backtest tab."
      >
        {listed && runs.length === 0 ? (
          <Typography color="text.secondary">No runs yet. Start one above; a single regime takes under a minute.</Typography>
        ) : (
          <RunsTable runs={runs} selectedId={runId} onSelect={select} onDelete={deleteRun} busy={busy} />
        )}
      </SectionCard>
    </>
  );
}

export default TrainingLab;
