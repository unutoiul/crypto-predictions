import { useMemo, useState } from 'react';
import {
  Alert, Box, Button, CircularProgress, FormControl, InputAdornment, InputLabel, MenuItem, Select, TableCell, TableRow,
  TextField, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { usePipeline, usePipelineDocument, useStepJob } from '../hooks/usePipeline';
import { intFmt, num, pct } from '../utils/format';
import { barsToTime, coinsText, entryShort, entryText, idTime, times } from '../utils/pipeline';
import DataTable from '../components/common/DataTable';
import JobProgress from '../components/common/JobProgress';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import SectionTitle from '../components/common/SectionTitle';
import { Delta, TileRow } from '../components/common/values';
import ModelReport from '../components/pipeline/ModelReport';
import PatternDetail from '../components/pipeline/PatternDetail';
import PatternTable, { PICKS_PER_TIMEFRAME, defaultPicks, rankedPatterns } from '../components/pipeline/PatternTable';
import { NothingYet, SavedList, SideChip, Trail, coinsCell, useDelete } from '../components/pipeline/shared';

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
  { label: 'Bars', align: 'left', render: (row) => (row.timeframes || []).join(', ') },
  { label: 'Impact from', render: (row) => times(row.threshold) },
  { label: 'Entry', align: 'left', render: (row) => entryShort(row) },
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

const HELP = {
  held: { meaning: 'How long every trade of the test is held: the same number of bars on every timeframe, so much shorter on fast bars.',
    example: '12 bars are 12 seconds on 1-second bars and 3 hours on 15-minute bars.' },
  typical: { meaning: 'The size of move a coin typically makes while the trade is open, up or down.',
    example: '±0.09% means a coin at $100 is usually within 9 cents of the entry when the trade closes.' },
  costShare: { meaning: 'The round-trip cost divided by the typical move over the trade. Above 1, the cost is larger than the move the trade is trying to catch.',
    example: '2.8× means a trade must move 2.8 typical moves the right way just to pay its costs.' },
  before: { meaning: 'The average result of the pattern’s trades on unseen months before the cost is taken off: what the pattern itself is worth.',
    example: '+0.01% before costs and −0.24% after: the pattern points the right way, the cost is larger.' },
};

/**
 * Why the timeframes end up where they do in the ranking: every trade pays the same cost, but the
 * move a trade can catch grows with the bar. One row per timeframe, each with its own best pattern.
 */
function TimeframesCompared({ training }) {
  const { rules, settings } = training;
  const cost = settings.cost_bps / 1e4;
  const rows = Object.entries(training.timeframes).map(([tf, info]) => {
    const traded = info.patterns.filter((row) => row.oos.n > 0);
    const best = [...traded].sort((a, b) => b.oos.net - a.oos.net)[0];
    return { tf, info, best, edges: info.patterns.filter((row) => row.oos.edge).length };
  });
  const [fast, slow] = [rows[0], rows[rows.length - 1]];
  const share = (row) => cost / row.info.typical_ref_move;
  return (
    <>
      <SectionTitle title="Timeframes compared"
        note={`Every trade of the test is entered ${entryText(settings)}, held ${rules.ref_horizon} bars and charged ${pct(cost, 2, false)}. The same cost weighs much more on fast bars, where a trade has minutes to move.`} />
      {rows.length > 1 && cost > 0 && share(fast) > 1 && (
        <Alert severity="info" sx={{ mb: 1 }}>
          On {fast.tf} bars a trade lasts {barsToTime(fast.tf, rules.ref_horizon)} and a coin typically moves
          ±{pct(fast.info.typical_ref_move, 2, false)} in that time: the {pct(cost, 2, false)} cost is {times(share(fast), 1)} that
          move. On {slow.tf} bars it lasts {barsToTime(slow.tf, rules.ref_horizon)} and the typical move is
          ±{pct(slow.info.typical_ref_move, 2, false)}: {times(1 / share(slow), 1)} the cost. So in one list ranked
          after costs the fast bars come last, even where their patterns point the right way before costs. Each
          timeframe has its own row here, and the bars buttons above the pattern table rank one timeframe on its own.
        </Alert>
      )}
      <DataTable columns={[{ label: 'Bars', align: 'left' }, { label: 'Each trade lasts', align: 'right', help: HELP.held },
        'Cases tested', { label: 'Typical move by then', align: 'right', help: HELP.typical },
        { label: 'Cost against that move', align: 'right', help: HELP.costShare }, 'Model skill',
        { label: 'Its best pattern', align: 'left' }, { label: 'Before costs, per trade', align: 'right', help: HELP.before },
        'After costs, per trade', 'Patterns with a tested edge']}>
        {rows.map(({ tf, info, best, edges }) => (
          <TableRow key={tf} hover>
            <TableCell>{tf}</TableCell>
            <TableCell align="right">{barsToTime(tf, rules.ref_horizon)}</TableCell>
            <TableCell align="right">{intFmt(info.scored)}</TableCell>
            <TableCell align="right">±{pct(info.typical_ref_move, 2, false)}</TableCell>
            <TableCell align="right">{cost > 0 ? times(cost / info.typical_ref_move, 2) : '–'}</TableCell>
            <TableCell align="right">{num(info.auc, 3)}</TableCell>
            <TableCell sx={{ whiteSpace: 'normal', minWidth: 200 }}>
              {best ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><SideChip side={best.side} variant="outlined" />{best.label}</Box> : '–'}
            </TableCell>
            <TableCell align="right">{best ? <Delta value={best.oos.net + cost} digits={3} /> : '–'}</TableCell>
            <TableCell align="right">{best ? <Delta value={best.oos.net} digits={2} /> : '–'}</TableCell>
            <TableCell align="right">{edges} of {info.patterns.length}</TableCell>
          </TableRow>
        ))}
      </DataTable>
    </>
  );
}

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
  const weekly = (training.settings.test_days || 30) < 28;       // a month or two of data is tested week by week
  const { summary, rules, settings } = training;
  const cost = settings.cost_bps / 1e4;
  const shownModel = tfs.includes(modelTf) ? modelTf : tfs[0];

  const toggle = (id) => onPicks(chosen.has(id) ? picks.filter((p) => p !== id) : [...picks, id]);

  return (
    <>
      <SectionCard
        title="Patterns, best first"
        subtitle={`Each pattern was traded on ${training.data.test_months} test months it had not been fitted to: in the direction that paid before the month began, entered ${entryText(settings)}, held ${rules.ref_horizon} bars, with ${pct(cost, 2, false)} taken off for costs. Tick the ones to carry into the backtest.`}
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
        {weekly && (
          <Alert severity="info" sx={{ mb: 2 }}>
            This history is too short to test month by month, so it was tested week by week: the first{' '}
            {settings.min_train_days} days only train, then each week is scored with what was known before it began.
            Where the tables say “month”, read “week”. An edge here needs trades on at least {rules.min_days} days
            and rests on {training.data.test_months} test week{training.data.test_months === 1 ? '' : 's'}: treat it as a first look, not a proof.
          </Alert>
        )}
        <TileRow tiles={[
          { label: 'Cases', value: intFmt(summary.cases), note: `${settings.coins.length} coins, ${tfs.join(', ')} bars` },
          { label: 'Test months', value: training.data.test_months, note: `after ${settings.min_train_days} days that only train` },
          { label: 'Round-trip cost assumed', value: pct(cost, 2, false), note: 'taken off every trade' },
          { label: 'Patterns with a tested edge', value: `${paid.length} of ${all.length}`, note: 'on months not seen' },
          { label: 'Model skill', value: skillRange(summary.auc), note: '0.50 is a coin flip' },
        ]} />
        <TimeframesCompared training={training} />
        <SectionTitle title="Every pattern"
          note="Ranked after costs over all the bars together, or over one timeframe with the buttons. “Before costs” is what the pattern itself is worth; the difference to “after costs” is the round trip." />
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 1 }}>
          <ToggleButtonGroup size="small" exclusive value={filter} onChange={(event, value) => value && setFilter(value)} aria-label="Bars">
            <ToggleButton value="all" sx={{ textTransform: 'none' }}>All bars</ToggleButton>
            {tfs.map((tf) => <ToggleButton key={tf} value={tf} sx={{ minWidth: 52, textTransform: 'none' }}>{tf}</ToggleButton>)}
          </ToggleButtonGroup>
          <Box sx={{ flexGrow: 1 }} />
          <Typography variant="body2" color="text.secondary">For the backtest:</Typography>
          <Button size="small" onClick={() => onPicks(defaultPicks(training))}>Best {PICKS_PER_TIMEFRAME} of each timeframe</Button>
          <Button size="small" disabled={!paid.length} onClick={() => onPicks(paid.map((row) => row.id))}>With a tested edge</Button>
          <Button size="small" disabled={!picks.length} onClick={() => onPicks([])}>None</Button>
        </Box>
        <PatternTable rows={rows} chosen={chosen} onToggle={toggle} openId={open?.id} onOpen={setOpenId} cost={cost} />
      </SectionCard>

      {open && (
        <SectionCard title={`${open.timeframe} bars: ${open.label}`} subtitle="The pattern selected in the table above.">
          <PatternDetail row={open} rules={rules} costBps={settings.cost_bps} delay={settings} />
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
  const { options, lists, ready, chain, selected, select, remove, chosen, choose, error, clearError } = usePipeline();
  const [cost, setCost] = useState('');
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const step = useStepJob('training');
  const deletion = useDelete('training', 'training', remove, log);
  const { document: training, loading, error: loadError } = usePipelineDocument('training', selected.training);
  const studies = lists.analysis || [];
  const trainings = lists.training;
  const study = chain.analysis;                 // the study in view is the one training starts from
  const costShown = cost === '' && options ? options.defaults.cost_bps / 100 : cost;
  const picks = training ? (chosen[training.id] ?? defaultPicks(training)) : [];

  const start = () => step.start({ analysis_id: study.id, cost_bps: Math.round(Number(costShown) * 10000) / 100 });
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
      <Trail current="training" onNavigate={onNavigate} />

      <SectionCard title="Train on a study"
        subtitle="Training uses the coins, period, timeframes, impact threshold and entry of the study, on every one of its timeframes. Two years for a dozen coins take about a minute and a half; with 1-minute bars about five.">
        {lists.analysis && studies.length === 0 ? (
          <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => onNavigate('/analysis')}>Open Analysis</Button>}>
            There is no study to train on yet. Run one in the Analysis tab first.
          </Alert>
        ) : (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', gap: 2 }}>
            <FormControl size="small" sx={{ minWidth: { xs: '100%', sm: 420 }, maxWidth: '100%' }}>
              <InputLabel id="training-study">Study</InputLabel>
              <Select labelId="training-study" label="Study" value={study?.id || ''} onChange={(e) => select('analysis', e.target.value)}>
                {studies.map((item) => (
                  <MenuItem key={item.id} value={item.id}>
                    {idTime(item.id)} · {coinsText(item.coins, 2)} · {(item.timeframes || []).join(', ')} · impacts from {times(item.threshold)} · entry {entryShort(item)}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
            <TextField size="small" type="number" label="Round-trip cost" value={costShown} sx={{ width: 190 }}
              onChange={(e) => setCost(e.target.value)} inputProps={{ step: 0.01, min: 0, max: 2 }}
              InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }}
              helperText="two fees plus the spread; the paper assumes 0.04" error={!validCost} />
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

      {ready && study && !selected.training && (
        <NothingYet what="training" from={`the study of ${idTime(study.id)}`}
          action="Select Start training above, or pick another study or a saved training." />
      )}
      {selected.training && !training && loading && <Loading py={4} />}
      {training && (
        <TrainingReport key={training.id} training={training} picks={picks} onPicks={(ids) => choose(training.id, ids)}
          onBacktest={backtest} />
      )}
    </>
  );
}

export default Patterns;
