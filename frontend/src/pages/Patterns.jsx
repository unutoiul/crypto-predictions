import { useMemo, useState } from 'react';
import {
  Alert, Box, Button, CircularProgress, FormControl, InputAdornment, InputLabel, MenuItem, Select, TextField,
  ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { usePipeline, usePipelineDocument } from '../hooks/usePipeline';
import { intFmt, num, pct } from '../utils/format';
import { coinsText, idTime, times } from '../utils/pipeline';
import JobProgress from '../components/common/JobProgress';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import { TileRow } from '../components/common/values';
import ModelReport from '../components/pipeline/ModelReport';
import PatternDetail from '../components/pipeline/PatternDetail';
import PatternTable, { defaultPicks, rankedPatterns } from '../components/pipeline/PatternTable';
import { SavedList, SideChip, Trail, coinsCell, lineage, useDelete, useStepJob } from '../components/pipeline/shared';

const DEFAULT_PICKS = 6;
const skillRange = (auc) => {
  const values = Object.values(auc || {});
  if (!values.length) return '–';
  const [low, high] = [Math.min(...values), Math.max(...values)];
  return low.toFixed(2) === high.toFixed(2) ? num(low, 2) : `${num(low, 2)} – ${num(high, 2)}`;
};

const COLUMNS = [
  { label: 'Study', align: 'left', render: (row) => idTime(row.analysis_id) || row.analysis_id },
  { label: 'Coins', align: 'left', render: coinsCell },
  { label: 'Period', align: 'left', render: (row) => `${row.start} → ${row.end}` },
  { label: 'Impact from', render: (row) => times(row.threshold) },
  { label: 'Cost', render: (row) => pct(row.cost_bps / 1e4, 2, false) },
  { label: 'Model skill', render: (row) => skillRange(row.auc) },
  { label: 'Patterns that paid', render: (row) => `${row.edges} of ${row.patterns}` },
  {
    label: 'Best pattern', align: 'left',
    render: (row) => (row.best
      ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><SideChip side={row.best.side} variant="outlined" />{row.best.timeframe} · {row.best.label}</Box>
      : '–'),
  },
];

function TrainingReport({ training, picks, onPicks, onBacktest }) {
  const tfs = Object.keys(training.timeframes);
  const [filter, setFilter] = useState('all');
  const [openId, setOpenId] = useState('');
  const [modelTf, setModelTf] = useState(tfs[0]);
  const rows = useMemo(() => rankedPatterns(training, filter), [training, filter]);
  const all = useMemo(() => rankedPatterns(training, 'all'), [training]);
  const chosen = new Set(picks);
  const open = rows.find((row) => row.id === openId) || rows[0];
  const paid = all.filter((row) => row.oos.edge);
  const best = all[0];
  const { summary, rules, settings } = training;
  const cost = settings.cost_bps / 1e4;
  const shownModel = tfs.includes(modelTf) ? modelTf : tfs[0];

  const toggle = (id) => onPicks(chosen.has(id) ? picks.filter((p) => p !== id) : [...picks, id]);

  return (
    <>
      <SectionCard
        title="Patterns, best first"
        subtitle={`Each pattern was traded on ${training.data.test_months} test months it had not been fitted to: in the direction that paid before the month began, held ${rules.ref_horizon} bars, with ${pct(cost, 2, false)} taken off for costs. Tick the ones to carry into the backtest.`}
        actions={(
          <Button variant="contained" endIcon={<ArrowForwardIcon />} onClick={onBacktest} disabled={picks.length === 0}
            sx={{ textTransform: 'none' }}>
            Backtest {picks.length} pattern{picks.length === 1 ? '' : 's'}
          </Button>
        )}
      >
        <Alert severity={paid.length ? 'success' : 'warning'} sx={{ mb: 2 }}>
          <Typography variant="subtitle2">
            {paid.length
              ? `${paid.length} of ${all.length} patterns have a tested edge.`
              : `No pattern has a tested edge: none of the ${all.length} paid reliably after costs.`}
          </Typography>
          <Typography variant="body2">
            {paid.length
              ? `The strongest is “${best.label}” on ${best.timeframe} bars: ${pct(best.oos.net, 2)} a trade after costs, in ${Math.round((best.oos.months_positive || 0) * best.oos.months)} of ${best.oos.months} test months.`
              : `The best, “${best.label}” on ${best.timeframe} bars, returned ${pct(best.oos.net, 2)} a trade after costs with a reliability of ${num(best.oos.t_stat, 1)}; ${rules.t_min} is required. A pattern has a tested edge when it pays at least half the cost again per trade, by that margin, in ${Math.round(rules.months_positive_min * 100)}% of the test months.`}
          </Typography>
        </Alert>
        <TileRow tiles={[
          { label: 'Cases', value: intFmt(summary.cases), note: `${settings.coins.length} coins, ${tfs.join(', ')} bars` },
          { label: 'Test months', value: training.data.test_months, note: `after ${settings.min_train_days} days that only train` },
          { label: 'Round-trip cost assumed', value: pct(cost, 2, false), note: 'taken off every trade' },
          { label: 'Patterns with a tested edge', value: `${paid.length} of ${all.length}`, note: 'on months not seen' },
          { label: 'Model skill', value: skillRange(summary.auc), note: '0.50 is a coin flip' },
        ]} />
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mt: 2, mb: 1 }}>
          <ToggleButtonGroup size="small" exclusive value={filter} onChange={(event, value) => value && setFilter(value)} aria-label="Bars">
            <ToggleButton value="all" sx={{ textTransform: 'none' }}>All bars</ToggleButton>
            {tfs.map((tf) => <ToggleButton key={tf} value={tf} sx={{ minWidth: 52, textTransform: 'none' }}>{tf}</ToggleButton>)}
          </ToggleButtonGroup>
          <Box sx={{ flexGrow: 1 }} />
          <Typography variant="body2" color="text.secondary">For the backtest:</Typography>
          <Button size="small" onClick={() => onPicks(all.slice(0, DEFAULT_PICKS).map((row) => row.id))}>Top {DEFAULT_PICKS}</Button>
          <Button size="small" disabled={!paid.length} onClick={() => onPicks(paid.map((row) => row.id))}>With a tested edge</Button>
          <Button size="small" disabled={!picks.length} onClick={() => onPicks([])}>None</Button>
        </Box>
        <PatternTable rows={rows} chosen={chosen} onToggle={toggle} openId={open?.id} onOpen={setOpenId} />
      </SectionCard>

      {open && (
        <SectionCard title={`${open.timeframe} bars: ${open.label}`} subtitle="The pattern selected in the table above.">
          <PatternDetail row={open} rules={rules} costBps={settings.cost_bps} />
        </SectionCard>
      )}

      <SectionCard
        title="The model behind the percentages"
        subtitle="One model per timeframe gives every case a probability that the coin goes on in Bitcoin’s direction. These are the percentages the live screen shows next to BUY and SELL."
        actions={(
          <ToggleButtonGroup size="small" exclusive value={shownModel} onChange={(event, value) => value && setModelTf(value)} aria-label="Bars">
            {tfs.map((tf) => <ToggleButton key={tf} value={tf} sx={{ minWidth: 52, textTransform: 'none' }}>{tf}</ToggleButton>)}
          </ToggleButtonGroup>
        )}
      >
        <ModelReport info={training.timeframes[shownModel]} timeframe={shownModel} rules={rules} costBps={settings.cost_bps} />
      </SectionCard>
    </>
  );
}

/** Step 3: rank the patterns of a study on months not seen, and train the model behind the percentages. */
function Patterns({ onAddLog, onNavigate }) {
  const { options, lists, selected, select, reload, remove, chosen, choose, error, clearError } = usePipeline('analysis', 'training', 'strategy');
  const [studyId, setStudyId] = useState('');
  const [cost, setCost] = useState('');
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const step = useStepJob('training', (finished) => {
    if (finished.status === 'completed' && finished.result) {
      log(`Training ${finished.result.id} finished`, 'success');
      reload('training', finished.result.id);
    } else if (finished.status === 'failed') {
      log(`Training failed: ${finished.error}`, 'error');
    }
  });
  const deletion = useDelete('training', 'training', remove, log);
  const { document: training, loading, error: loadError } = usePipelineDocument('training', selected.training);
  const studies = lists.analysis || [];
  const trainings = lists.training;
  const study = studies.find((item) => item.id === (studyId || selected.analysis)) || studies[0];
  const costShown = cost === '' && options ? options.defaults.cost_bps / 100 : cost;
  const chain = lineage(lists, 'training', selected.training);
  const picks = training ? (chosen[training.id] ?? defaultPicks(training)) : [];

  const start = async () => {
    const started = await step.start({ analysis_id: study.id, cost_bps: Math.round(Number(costShown) * 10000) / 100 });
    if (started) log(`Started: ${started.title}`);
  };
  const backtest = () => {
    choose(training.id, picks);
    onNavigate('/backtest');
  };
  const problem = step.error || error || loadError || deletion.error;
  const validCost = costShown !== '' && Number(costShown) >= 0 && Number(costShown) <= 2;

  return (
    <>
      <PageHeader title="Training">
        Choose a saved study and select <strong>Start training</strong>. Every case of the study is
        sorted into named patterns, each pattern is traded on months it was not fitted to, and a model learns the
        probability behind each signal. The result is a ranking, best first, to choose from for the{' '}
        <strong>Backtest</strong>.
      </PageHeader>
      <Trail current="training" {...chain} onNavigate={onNavigate} />

      <SectionCard title="Train on a study"
        subtitle="Training uses the coins, period, timeframes and impact threshold of the study. Two years for a dozen coins take about a minute and a half.">
        {lists.analysis && studies.length === 0 ? (
          <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => onNavigate('/analysis')}>Open Analysis</Button>}>
            There is no study to train on yet. Run one in the Analysis tab first.
          </Alert>
        ) : (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', gap: 2 }}>
            <FormControl size="small" sx={{ minWidth: { xs: '100%', sm: 420 }, maxWidth: '100%' }}>
              <InputLabel id="training-study">Study</InputLabel>
              <Select labelId="training-study" label="Study" value={study?.id || ''} onChange={(e) => setStudyId(e.target.value)}>
                {studies.map((item) => (
                  <MenuItem key={item.id} value={item.id}>
                    {idTime(item.id)} · {coinsText(item.coins, 2)} · impacts from {times(item.threshold)} · {item.start} → {item.end}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
            <TextField size="small" type="number" label="Round-trip cost" value={costShown} sx={{ width: 190 }}
              onChange={(e) => setCost(e.target.value)} inputProps={{ step: 0.05, min: 0, max: 2 }}
              InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }}
              helperText="two fees plus the spread" error={!validCost} />
            <Button variant="contained" size="large" onClick={start} disabled={step.busy || !study || !validCost}
              startIcon={step.busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
              {step.busy ? 'Training…' : 'Start training'}
            </Button>
          </Box>
        )}
        {problem && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => { step.clearError(); clearError(); deletion.clear(); }}>{problem}</Alert>
        )}
        <JobProgress job={step.job} />
      </SectionCard>

      <SectionCard title="Saved trainings" subtitle="Select one to read its ranking below. The backtest builds strategies from the patterns of a training.">
        {!trainings && <Loading />}
        {trainings && trainings.length === 0 && <Typography color="text.secondary">No training yet. Start one above.</Typography>}
        {trainings && trainings.length > 0 && (
          <SavedList rows={trainings} columns={COLUMNS} selectedId={selected.training} busy={step.busy} what="training"
            onSelect={(id) => select('training', id)} onDelete={deletion.run} />
        )}
      </SectionCard>

      {selected.training && !training && loading && <Loading py={4} />}
      {training && (
        <TrainingReport key={training.id} training={training} picks={picks} onPicks={(ids) => choose(training.id, ids)}
          onBacktest={backtest} />
      )}
    </>
  );
}

export default Patterns;
