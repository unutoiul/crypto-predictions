import { useEffect, useState } from 'react';
import { Alert, Chip, Typography } from '@mui/material';
import { usePipeline, usePipelineDocument, useStepJob } from '../hooks/usePipeline';
import { intFmt } from '../utils/format';
import { entryShort, times } from '../utils/pipeline';
import JobProgress from '../components/common/JobProgress';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import StudyForm from '../components/pipeline/StudyForm';
import StudyReport from '../components/pipeline/StudyReport';
import { SavedList, Trail, coinsCell, useDelete } from '../components/pipeline/shared';

const COLUMNS = [
  { label: 'Coins', align: 'left', render: coinsCell },
  { label: 'Period', align: 'left', render: (row) => `${row.start} → ${row.end}` },
  { label: 'Timeframes', align: 'left', render: (row) => (row.timeframes || []).join(', ') },
  { label: 'Impact from', render: (row) => times(row.threshold) },
  { label: 'Entry', align: 'left', render: (row) => entryShort(row) },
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
  const { options, lists, selected, select, remove, refreshOptions, error, clearError } = usePipeline();
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const step = useStepJob('analysis');
  const [base, setBase] = useState('1m');       // the bars a new study is built from: one-minute or one-second
  const { document: study, loading, error: loadError } = usePipelineDocument('analysis', selected.analysis);
  const studies = lists.analysis;
  const deletion = useDelete('analysis', 'study', remove, log);
  const train = () => onNavigate('/training');      // the study in view is the one training starts from
  const problem = step.error || error || loadError || deletion.error;
  // what is stored can change in step 1: read it again each time this tab opens, and start the form from it
  useEffect(() => {
    refreshOptions();
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const storedKey = [...(options?.stored || []), ...(options?.stored_seconds || [])]
    .map((row) => `${row.symbol}:${row.first}:${row.last}`).join(',');

  return (
    <>
      <PageHeader title="Analysis">
        Choose coins and a period and select <strong>Run the study</strong>. It finds every large
        Bitcoin move (an <em>impact</em>) on 1-second to 15-minute bars and measures what each coin did in that bar and
        afterwards. The saved study is what <strong>Training</strong> starts from.
      </PageHeader>
      <Trail current="analysis" onNavigate={onNavigate} />

      <SectionCard title="New study"
        subtitle="Choose from the price history downloaded in step 1. The study builds the longer bars from the one-minute bars, or from the one-second bars when the 1s timeframe is studied.">
        {options ? <StudyForm key={`${base}|${storedKey}`} options={options} busy={step.busy} onRun={step.start} base={base} onBase={setBase}
          onOpenDownload={() => onNavigate('/download')} /> : <Loading />}
        {problem && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => { step.clearError(); clearError(); deletion.clear(); }}>{problem}</Alert>
        )}
        <JobProgress job={step.job} />
      </SectionCard>

      <SectionCard title="Saved studies" subtitle="Select one to read it below. Training can start from any of them.">
        {!studies && <Loading />}
        {studies && studies.length === 0 && (
          <Typography color="text.secondary">No study yet. Run one above; two years of bars for a dozen coins take about a minute and a half with 1-minute bars, half a minute without.</Typography>
        )}
        {studies && studies.length > 0 && (
          <SavedList rows={studies} columns={COLUMNS} selectedId={selected.analysis} busy={step.busy} what="study"
            onSelect={(id) => select('analysis', id)} onDelete={deletion.run} />
        )}
      </SectionCard>

      {selected.analysis && !study && loading && <Loading py={4} />}
      {study && <StudyReport study={study} onTrain={train} costBps={options?.defaults.cost_bps} />}
    </>
  );
}

export default Study;
