import { useEffect } from 'react';
import { Alert, Chip, Typography } from '@mui/material';
import { usePipeline, usePipelineDocument } from '../hooks/usePipeline';
import { intFmt } from '../utils/format';
import JobProgress from '../components/common/JobProgress';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import StudyForm from '../components/pipeline/StudyForm';
import StudyReport from '../components/pipeline/StudyReport';
import { SavedList, Trail, coinsCell, lineage, useDelete, useStepJob } from '../components/pipeline/shared';

const COLUMNS = [
  { label: 'Coins', align: 'left', render: coinsCell },
  { label: 'Period', align: 'left', render: (row) => `${row.start} → ${row.end}` },
  { label: 'Timeframes', align: 'left', render: (row) => (row.timeframes || []).join(', ') },
  { label: 'Impact from', render: (row) => `${row.threshold}×` },
  { label: 'Cases', render: (row) => intFmt(row.cases) },
  {
    label: 'Clear readings',
    render: (row) => (row.clear_findings
      ? <Chip size="small" color="primary" label={row.clear_findings} />
      : <Chip size="small" variant="outlined" label="none" />),
  },
];

/** Step 2: study how the chosen coins respond to Bitcoin impacts. The saved study is what training starts from. */
function Study({ onAddLog, onNavigate }) {
  const { options, lists, selected, select, reload, remove, refreshOptions, error, clearError } = usePipeline('analysis', 'training', 'strategy');
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const step = useStepJob('analysis', (finished) => {
    if (finished.status === 'completed' && finished.result) {
      log(`Study ${finished.result.id} finished`, 'success');
      reload('analysis', finished.result.id);
    } else if (finished.status === 'failed') {
      log(`Study failed: ${finished.error}`, 'error');
    }
  });
  const { document: study, loading, error: loadError } = usePipelineDocument('analysis', selected.analysis);
  const studies = lists.analysis;
  const chain = lineage(lists, 'analysis', selected.analysis);

  const run = async (settings) => {
    const started = await step.start(settings);
    if (started) log(`Started: ${started.title}`);
  };
  const deletion = useDelete('analysis', 'study', remove, log);
  const train = () => {
    select('analysis', study.id);
    onNavigate('/training');
  };
  const problem = step.error || error || loadError || deletion.error;
  // what is stored can change in step 1: read it again each time this tab opens, and start the form from it
  useEffect(() => {
    refreshOptions();
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const storedKey = (options?.stored || []).map((row) => `${row.symbol}:${row.first}:${row.last}`).join(',');

  return (
    <>
      <PageHeader title="Analysis">
        Choose coins and a period and select <strong>Run the study</strong>. It finds every large
        Bitcoin move (an <em>impact</em>) on 1-minute to 1-hour bars and measures what each coin did in that bar and
        afterwards. The saved study is what <strong>Training</strong> starts from.
      </PageHeader>
      <Trail current="analysis" {...chain} onNavigate={onNavigate} />

      <SectionCard title="New study"
        subtitle="Choose from the price history downloaded in step 1. The study builds the longer bars from the one-minute bars.">
        {options ? <StudyForm key={storedKey} options={options} busy={step.busy} onRun={run} onOpenDownload={() => onNavigate('/download')} /> : <Loading />}
        {problem && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => { step.clearError(); clearError(); deletion.clear(); }}>{problem}</Alert>
        )}
        <JobProgress job={step.job} />
      </SectionCard>

      <SectionCard title="Saved studies" subtitle="Select one to read it below. Training can start from any of them.">
        {!studies && <Loading />}
        {studies && studies.length === 0 && (
          <Typography color="text.secondary">No study yet. Run one above; two years of bars for a dozen coins take about half a minute.</Typography>
        )}
        {studies && studies.length > 0 && (
          <SavedList rows={studies} columns={COLUMNS} selectedId={selected.analysis} busy={step.busy} what="study"
            onSelect={(id) => select('analysis', id)} onDelete={deletion.run} />
        )}
      </SectionCard>

      {selected.analysis && !study && loading && <Loading py={4} />}
      {study && <StudyReport study={study} onTrain={train} />}
    </>
  );
}

export default Study;
