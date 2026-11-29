import { Alert } from '@mui/material';
import { useRuns } from '../hooks/useRuns';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import RunPicker from '../components/backtest/RunPicker';
import RunResults from '../components/backtest/RunResults';

function Backtest() {
  const { runs, listed, runId, select, results, loadingRun, error, regime, selectRegime } = useRuns();
  return (
    <>
      <PageHeader title="Backtest of the one-minute strategy">
        Choose a run under <strong>Saved run</strong>. Its models are traded over the week they were not trained on:
        first as the paper assumes, then with realistic fills, different exit rules and the signal removed. The
        charts show where the result holds and where it disappears.
      </PageHeader>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {!listed && !error && <Loading py={4} />}
      {listed && runs.length === 0 && !error && (
        <Alert severity="info">No runs yet. Start one in the Training tab; a single regime takes under a minute.</Alert>
      )}
      {runs.length > 0 && <RunPicker runs={runs} runId={runId} onSelect={select} results={results} />}
      {runId && !results && loadingRun && <Loading py={4} />}
      {results && <RunResults results={results} regime={regime} onSelectRegime={selectRegime} />}
    </>
  );
}

export default Backtest;
