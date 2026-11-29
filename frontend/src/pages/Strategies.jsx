import { useMemo, useState } from 'react';
import {
  Alert, Box, Button, Checkbox, Chip, CircularProgress, FormControl, FormControlLabel, Grid, InputAdornment, InputLabel,
  MenuItem, Select, TableCell, TableRow, TextField, Typography,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { usePipeline, usePipelineDocument, useStepJob } from '../hooks/usePipeline';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions } from '../theme/charts';
import { intFmt, num, pct } from '../utils/format';
import { coinsText, entryShort, entryText, idTime, patternId, splitPatternId, times } from '../utils/pipeline';
import Chart from '../components/common/Chart';
import DataTable from '../components/common/DataTable';
import JobProgress from '../components/common/JobProgress';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import SectionTitle from '../components/common/SectionTitle';
import { Delta, TileRow } from '../components/common/values';
import { defaultPicks } from '../components/pipeline/PatternTable';
import StrategyDetail from '../components/pipeline/StrategyDetail';
import StrategyTable from '../components/pipeline/StrategyTable';
import { EdgeChip, NothingYet, SavedList, SideChip, Trail, useDelete } from '../components/pipeline/shared';

const COLUMNS = [
  { label: 'Name', align: 'left', render: (row) => row.name || '–' },
  { label: 'Training', align: 'left', render: (row) => idTime(row.training_id) || row.training_id },
  { label: 'Bars', align: 'left', render: (row) => (row.timeframes || []).join(', ') },
  { label: 'Strategies built', render: (row) => `${row.built} of ${row.patterns}` },
  { label: 'With a tested edge', render: (row) => row.edges },
  { label: 'Trades on unseen months', render: (row) => intFmt(row.trades) },
  { label: 'Cost', render: (row) => pct(row.cost_bps / 1e4, 2, false) },
  {
    label: 'Best strategy', align: 'left',
    render: (row) => (row.best
      ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><SideChip side={row.best.side} variant="outlined" />{row.best.timeframe} · {row.best.label}</Box>
      : '–'),
  },
];

const BEFORE_COSTS = {
  label: 'Before costs, per trade', align: 'right',
  help: { meaning: 'The average result of the trades on unseen months before the cost is taken off: what the signals themselves are worth.',
    example: '+0.05% before costs and −0.20% after: the plan makes money, the round trip takes more.' },
};

/** Number of trade plans the builder tries for one pattern. */
function planCount(ladder) {
  const n = ladder.targets.length;
  const triples = (n * (n - 1) * (n - 2)) / 6;
  return ladder.stops.length * triples * ladder.holds.length * 2 * ladder.confidence.length * 2;
}

function StrategyReport({ strategy, onLive }) {
  const built = strategy.items.filter((item) => item.status === 'ok');
  const ranked = useMemo(
    // a tested edge first, then strategies that traded (by reliability), then those no month was worth trading
    () => [...strategy.items].sort((a, b) => (Number(b.status === 'ok') - Number(a.status === 'ok'))
      || (Number(b.edge) - Number(a.edge)) || (Number((b.oos?.n || 0) > 0) - Number((a.oos?.n || 0) > 0))
      || ((b.oos?.t_stat || 0) - (a.oos?.t_stat || 0))),
    [strategy]
  );
  const [openKey, setOpenKey] = useState('');
  const open = built.find((item) => `${item.timeframe}|${item.pattern}` === openKey) || ranked.find((item) => item.status === 'ok');
  const paid = built.filter((item) => item.edge);
  const best = ranked.find((item) => item.status === 'ok');
  const tfs = Object.keys(strategy.by_timeframe);
  const { summary, settings, rules } = strategy;

  return (
    <>
      <SectionCard
        title="What the backtest says"
        subtitle={`For each pattern the builder searched ${intFmt(settings.plans)} trade plans. Each test month was traded with the plan that was best on the months before it, entered ${entryText(settings.delay_minutes)} and followed on the one-minute path, with ${pct(settings.cost_bps / 1e4, 2, false)} taken off every trade.`}
        actions={(
          <Button variant="contained" endIcon={<ArrowForwardIcon />} onClick={onLive} disabled={built.length === 0} sx={{ textTransform: 'none' }}>
            Watch this strategy live
          </Button>
        )}
      >
        <Alert severity={paid.length ? 'success' : 'warning'} sx={{ mb: 2 }}>
          <Typography variant="subtitle2">
            {paid.length
              ? `${paid.length} of ${built.length} strategies have a tested edge.`
              : `No strategy has a tested edge${built.length ? `: none of the ${built.length} paid reliably on months not seen` : ''}.`}
          </Typography>
          {best && (
            <Typography variant="body2">
              {paid.length ? 'The strongest' : 'The best'} is “{best.label}” on {best.timeframe} bars:{' '}
              {best.oos.n ? `${pct(best.oos.net, 2)} a trade after costs over ${intFmt(best.oos.n)} trades, reliability ${num(best.oos.t_stat, 1)} (${rules.t_min} is required).` : 'no test month was worth trading.'}
              {!paid.length && ' A stop and three targets change how a trade ends, not whether the signal behind it is right: without an edge in the signal, costs decide the result.'}
            </Typography>
          )}
        </Alert>
        <TileRow tiles={[
          { label: 'Strategies built', value: `${built.length} of ${strategy.items.length}`, note: `on ${summary.timeframes.join(', ')} bars` },
          { label: 'With a tested edge', value: paid.length, note: 'on months not seen' },
          { label: 'Trades on unseen months', value: intFmt(summary.trades), note: `${settings.coins.length} coins` },
          { label: 'Round-trip cost assumed', value: pct(settings.cost_bps / 1e4, 2, false), note: 'taken off every trade' },
          { label: 'Plans searched', value: intFmt(settings.plans), note: 'for each pattern' },
        ]} />
        {tfs.length > 0 && (
          <Grid container spacing={3}>
            <Grid item xs={12} lg={5}>
              <SectionTitle title="Timeframes compared" note="Average result per trade after costs on unseen months, all strategies of a timeframe together." />
              <Chart options={groupedBarOptions({
                categories: tfs.map((tf) => `${tf} bars`),
                series: [{
                  name: 'Per trade, after costs', color: CHART_COLORS.accent,
                  values: tfs.map((tf) => {
                    const net = strategy.by_timeframe[tf].net;
                    return net === null ? null : { y: net * 100, color: net >= 0 ? CHART_COLORS.accent : CHART_COLORS.negative };
                  }),
                }],
                format: VALUE_FORMATS.signedPercent2,
              })} />
            </Grid>
            <Grid item xs={12} lg={7}>
              <SectionTitle title="The same in numbers" />
              <DataTable columns={['Bars', 'Strategies', 'Trades', 'Trades won', BEFORE_COSTS, 'After costs, per trade', 'Reliability',
                'Months in profit', { label: 'Verdict', align: 'left' }]}>
                {tfs.map((tf) => {
                  const row = strategy.by_timeframe[tf];
                  return (
                    <TableRow key={tf} hover>
                      <TableCell>{tf}</TableCell>
                      <TableCell align="right">{row.patterns}</TableCell>
                      <TableCell align="right">{intFmt(row.n)}</TableCell>
                      <TableCell align="right">{pct(row.win_rate, 0, false)}</TableCell>
                      <TableCell align="right">{row.n ? <Delta value={row.net + settings.cost_bps / 1e4} digits={3} /> : '–'}</TableCell>
                      <TableCell align="right"><Delta value={row.net} digits={2} /></TableCell>
                      <TableCell align="right">{row.n ? num(row.t_stat, 1) : '–'}</TableCell>
                      <TableCell align="right">{row.months ? `${Math.round((row.months_positive || 0) * row.months)} of ${row.months}` : '–'}</TableCell>
                      <TableCell><EdgeChip edge={row.edge} /></TableCell>
                    </TableRow>
                  );
                })}
              </DataTable>
            </Grid>
          </Grid>
        )}
        <SectionTitle title="The strategies"
          note="Stop and targets are shown for a coin with the pattern’s typical move; “Targets reached” is the share of trades that got to target 1, 2 and 3. Select a row for its detail." />
        <StrategyTable items={ranked} openKey={open ? `${open.timeframe}|${open.pattern}` : ''} onOpen={setOpenKey} />
      </SectionCard>

      {open && (
        <SectionCard title={`${open.timeframe} bars: ${open.label}`} subtitle="The strategy selected in the table above.">
          <StrategyDetail item={open} strategy={strategy} />
        </SectionCard>
      )}
    </>
  );
}

/** Step 4: build a stop and three targets for the chosen patterns and test them on months not seen. */
function Strategies({ onAddLog, onNavigate }) {
  const { options, lists, ready, chain, selected, select, remove, chosen, choose, error, clearError } = usePipeline();
  const [cost, setCost] = useState('');
  const [name, setName] = useState('');
  const [everyTf, setEveryTf] = useState(false);
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const step = useStepJob('strategy');
  const deletion = useDelete('strategy', 'strategy', remove, log);
  const trainings = lists.training || [];
  const strategies = lists.strategy;
  const trainingId = selected.training;         // the training in view is the one a strategy is built from
  const { document: training } = usePipelineDocument('training', trainingId);
  const { document: strategy, loading, error: loadError } = usePipelineDocument('strategy', selected.strategy);

  const picks = training ? (chosen[training.id] ?? defaultPicks(training)) : [];
  const labels = useMemo(() => {
    const out = {};
    if (training) {
      Object.entries(training.timeframes).forEach(([tf, info]) => info.patterns.forEach((row) => {
        out[patternId(tf, row.key)] = { label: row.label, side: row.side, edge: row.oos.edge };
      }));
    }
    return out;
  }, [training]);
  const toBuild = useMemo(() => {
    if (!training) return [];
    const tfs = Object.keys(training.timeframes);
    const wanted = picks.filter((id) => labels[id]).map(splitPatternId);
    if (!everyTf) return wanted;
    const keys = [...new Set(wanted.map((item) => item.pattern))];
    return keys.flatMap((pattern) => tfs.map((timeframe) => ({ timeframe, pattern })));
  }, [training, picks, labels, everyTf]);
  const costShown = cost === '' && training ? training.settings.cost_bps / 100 : cost;
  const validCost = costShown !== '' && Number(costShown) >= 0 && Number(costShown) <= 2;
  const ladder = options?.defaults.ladder;

  const build = () => step.start({
    training_id: training.id, patterns: toBuild, name: name.trim() || undefined,
    cost_bps: Math.round(Number(costShown) * 10000) / 100,
  });
  const live = () => onNavigate('/live');         // the strategy in view is the one the live screen reads
  const bars = [...new Set(toBuild.map((item) => item.timeframe))];
  const left = training ? Object.keys(training.timeframes).filter((tf) => !bars.includes(tf)) : [];
  const problem = step.error || error || loadError || deletion.error;

  return (
    <>
      <PageHeader title="Backtest">
        The patterns ticked in <strong>Training</strong> arrive here. Select{' '}
        <strong>Build and test</strong>: for each pattern the builder searches a stop-loss, three take-profit levels
        and a holding time, then trades the result on months that played no part in choosing it. A built strategy
        can be watched on the <strong>Live Dashboard</strong>.
      </PageHeader>
      <Trail current="strategy" onNavigate={onNavigate} />

      <SectionCard title="Build strategies"
        subtitle={ladder ? `The search covers ${intFmt(planCount(ladder))} trade plans per pattern: buy or sell, ${ladder.stops.length} stops, every rising triple of ${ladder.targets.length} targets, ${ladder.holds.length} holding times (${ladder.holds.join(', ')} bars), stop moved to the entry or not, with or without the model's backing.` : undefined}>
        {lists.training && trainings.length === 0 ? (
          <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => onNavigate('/training')}>Open Training</Button>}>
            There is no training to build on yet. Train on a study in the Training tab first.
          </Alert>
        ) : (
          <>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', gap: 2, mb: 2 }}>
              <FormControl size="small" sx={{ minWidth: { xs: '100%', sm: 420 }, maxWidth: '100%' }}>
                <InputLabel id="strategy-training">Training</InputLabel>
                <Select labelId="strategy-training" label="Training" value={trainingId} onChange={(e) => select('training', e.target.value)}>
                  {trainings.map((item) => (
                    <MenuItem key={item.id} value={item.id}>
                      {idTime(item.id)} · {coinsText(item.coins, 2)} · {(item.timeframes || []).join(', ')} · impacts from {times(item.threshold)} · entry {entryShort(item.delay_minutes)} · {item.edges} of {item.patterns} patterns paid
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
              <TextField size="small" type="number" label="Round-trip cost" value={costShown} sx={{ width: 190 }}
                onChange={(e) => setCost(e.target.value)} inputProps={{ step: 0.01, min: 0, max: 2 }}
                InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }} error={!validCost}
                helperText="0.25 for spot, about 0.10 for futures" />
              <TextField size="small" label="Name (optional)" value={name} onChange={(e) => setName(e.target.value.slice(0, 60))} sx={{ width: 240 }} />
            </Box>
            <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
              Patterns to build ({toBuild.length}){bars.length > 0 && ` on ${bars.join(', ')} bars`}
            </Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mb: 1 }}>
              {!training && trainingId && <CircularProgress size={18} />}
              {!trainingId && (
                <Typography variant="body2" color="text.secondary">
                  The study in view has not been trained yet. Choose a training above, or train on the study in the Training tab.
                </Typography>
              )}
              {training && picks.filter((id) => labels[id]).map((id) => {
                const { timeframe } = splitPatternId(id);
                return (
                  <Chip key={id} size="small" label={`${everyTf ? '' : `${timeframe} · `}${labels[id].label}`}
                    color={labels[id].edge ? 'success' : 'default'} variant={labels[id].edge ? 'filled' : 'outlined'}
                    onDelete={() => choose(training.id, picks.filter((p) => p !== id))} />
                );
              })}
              {training && picks.length === 0 && (
                <Typography variant="body2" color="text.secondary">Nothing is ticked. Tick patterns in the Training tab.</Typography>
              )}
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mb: 2 }}>
              <FormControlLabel
                control={<Checkbox size="small" checked={everyTf} onChange={(e) => setEveryTf(e.target.checked)} />}
                label={`Test each of them on every timeframe (${training ? Object.keys(training.timeframes).join(', ') : ''})`} />
              <Button size="small" onClick={() => onNavigate('/training')}>Change the selection in Training</Button>
            </Box>
            {training && toBuild.length > 0 && left.length > 0 && (
              <Alert severity="info" sx={{ mb: 2 }}>
                Nothing is ticked on {left.join(', ')} bars, so the strategy will not trade them and the Live Dashboard
                will not watch them. Tick a pattern of {left.length === 1 ? 'that timeframe' : 'those timeframes'} in
                Training, or tick the box above, to carry {left.length === 1 ? 'it' : 'them'} along.
              </Alert>
            )}
            <Button variant="contained" size="large" onClick={build} disabled={step.busy || !training || toBuild.length === 0 || !validCost}
              startIcon={step.busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
              {step.busy ? 'Building…' : 'Build and test'}
            </Button>
          </>
        )}
        {problem && (
          <Alert severity="error" sx={{ mt: 2 }} onClose={() => { step.clearError(); clearError(); deletion.clear(); }}>{problem}</Alert>
        )}
        <JobProgress job={step.job} />
      </SectionCard>

      <SectionCard title="Saved strategies" subtitle="Select one to read its test below. The Live Dashboard reads any of them.">
        {!strategies && <Loading />}
        {strategies && strategies.length === 0 && <Typography color="text.secondary">No strategy yet. Build one above.</Typography>}
        {strategies && strategies.length > 0 && (
          <SavedList rows={strategies} columns={COLUMNS} selectedId={selected.strategy} busy={step.busy} what="strategy"
            onSelect={(id) => select('strategy', id)} onDelete={deletion.run} />
        )}
      </SectionCard>

      {ready && chain.training && !selected.strategy && (
        <NothingYet what="strategy" from={`the training of ${idTime(chain.training.id)}`}
          action="Select Build and test above, or pick another training or a saved strategy." />
      )}
      {selected.strategy && !strategy && loading && <Loading py={4} />}
      {strategy && <StrategyReport key={strategy.id} strategy={strategy} onLive={live} />}
    </>
  );
}

export default Strategies;
