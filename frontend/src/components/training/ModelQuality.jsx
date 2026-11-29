import { Alert, Box, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, coinColors, groupedBarOptions, xyOptions } from '../../theme/charts';
import { intFmt, num, pct, thr } from '../../utils/format';
import { controlLabel, featureLabel } from '../../utils/labels';
import { dailyGrowth, leaderShare, mean, pooledCalibration, smallCaps } from '../../utils/runStats';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionTitle from '../common/SectionTitle';
import { Swatch } from '../common/values';
import { TileRow } from '../backtest/resultParts';

const ENTRY = { name: 'Entry model', color: CHART_COLORS.accent };
const HOLD = { name: 'Hold model', color: CHART_COLORS.alternate };
const KINDS = [['entry', ENTRY], ['hold', HOLD]];
/** Probability bins with fewer rows than this share of the test minutes are too noisy to draw. */
const MIN_BIN_SHARE = 0.002;
const whole = (v) => `${v.toFixed(0)}%`;

function Scores({ coins, order }) {
  const series = (key, scale = 1) => KINDS.map(([kind, look]) => ({
    ...look, values: order.map((s) => { const v = coins[s].model[kind][key]; return v === null || v === undefined ? null : v * scale; }),
  }));
  const lift = KINDS.map(([kind, look]) => ({
    ...look,
    values: order.map((s) => {
      const m = coins[s].model[kind];
      return m.precision === null || m.precision === undefined ? null : (m.precision - m.base_rate) * 100;
    }),
  }));
  const lowest = Math.min(...series('auc').flatMap((s) => s.values).filter((v) => v !== null));
  return (
    <Grid container spacing={3}>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Can the models tell a good minute from a bad one?"
          note="AUC on the test week. Bars start at 0.5, the score of a coin flip." />
        <Chart options={groupedBarOptions({
          categories: order, series: series('auc'), format: VALUE_FORMATS.score, axisSuffix: '', baseline: 0.5,
          min: Math.min(0.48, lowest - 0.01),
        })} />
      </Grid>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="How much better than chance are their picks?"
          note="Share of the picked minutes that beat the threshold, minus the share of all minutes that did. In percentage points." />
        <Chart options={groupedBarOptions({ categories: order, series: lift, format: VALUE_FORMATS.points, axisSuffix: '' })} />
      </Grid>
    </Grid>
  );
}

function Confidence({ coins, small }) {
  const tables = KINDS.map(([kind, look]) => ({
    look, bins: pooledCalibration(small.map((s) => coins[s].model[kind].calibration)),
  }));
  if (tables.every((t) => t.bins.length === 0)) return null;
  const calibration = [
    { kind: 'reference', name: 'Perfectly calibrated', points: [[0, 0], [100, 100]] },
    ...tables.map(({ look, bins }) => ({
      ...look, markers: true,
      points: bins.filter((b) => b.share >= MIN_BIN_SHARE).map((b) => [b.predicted * 100, b.observed * 100]),
    })),
  ];
  const spread = tables.map(({ look, bins }) => ({
    ...look, points: bins.map((b) => [((b.lo + b.hi) / 2) * 100, b.share * 100]),
  }));
  return (
    <Grid container spacing={3}>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="When a model says 60%, does it happen 60% of the time?"
          note="Small caps pooled, test week. On the grey line the stated probability is exactly right." />
        <Chart options={xyOptions({
          series: calibration,
          x: { title: 'Model’s probability', suffix: '%', min: 0, max: 100, tick: 20, format: whole },
          y: { title: 'Share that came true', suffix: '%', min: 0, max: 100, tick: 20, format: whole },
        })} />
      </Grid>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="How sure are the models?"
          note="Share of test minutes at each probability. A model acts only to the right of 50%; most minutes sit close to that line." />
        <Chart options={xyOptions({
          series: spread,
          x: { title: 'Model’s probability', suffix: '%', min: 0, max: 100, tick: 20, format: whole, mark: { value: 50 } },
          y: { title: 'Share of minutes', suffix: '%', min: 0, format: (v) => `${v.toFixed(1)}%` },
        })} />
      </Grid>
    </Grid>
  );
}

function Sources({ result, coins, order, small, leader }) {
  const base = result.baseline;
  const hasImportance = order.some((s) => leaderShare(coins[s].model.entry.importance) !== null);
  const variants = [
    { name: 'baseline', scores: Object.fromEntries(small.map((s) => [s, coins[s].model])) },
    ...Object.entries(result.controls || {}).filter(([, c]) => c.model).map(([name, c]) => ({ name, scores: c.model })),
  ].map((v) => ({
    label: controlLabel(v.name, leader),
    value: mean(small.map((s) => v.scores[s]?.entry?.auc)),
    color: v.name === 'baseline' ? CHART_COLORS.accent : CHART_COLORS.context,
  })).filter((v) => v.value !== null);
  if (!hasImportance && variants.length < 2) return null;

  const features = base.features || [];
  const perFeature = features.map((name) => ({
    name,
    entry: mean(small.map((s) => coins[s].model.entry.importance?.[name])),
    hold: mean(small.map((s) => coins[s].model.hold.importance?.[name])),
  }));
  return (
    <Grid container spacing={3}>
      {hasImportance && (
        <Grid item xs={12} lg={6}>
          <SectionTitle title={`How much do the models lean on ${leader}?`}
            note={`Share of each model's learning that came from ${leader}'s inputs. The rest came from the coin's own.`} />
          <Chart options={groupedBarOptions({
            categories: order,
            series: KINDS.map(([kind, look]) => ({
              ...look,
              values: order.map((s) => { const v = leaderShare(coins[s].model[kind].importance); return v === null ? null : v * 100; }),
            })),
            format: VALUE_FORMATS.wholePercent, min: 0, max: 100,
          })} />
          {features.length > 2 && (
            <Typography variant="caption" color="text.secondary" component="div">
              Small-cap average per input (entry / hold): {perFeature.map((f) =>
                `${featureLabel(f.name, leader)} ${pct(f.entry, 0, false)} / ${pct(f.hold, 0, false)}`).join(' · ')}
            </Typography>
          )}
        </Grid>
      )}
      {variants.length > 1 && (
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Which input carries the skill?"
            note="Entry AUC of the small caps when the models are retrained with an input removed or replaced. Bars start at 0.5." />
          <Chart options={groupedBarOptions({
            categories: variants.map((v) => v.label),
            series: [{ name: 'Entry AUC', color: CHART_COLORS.context, values: variants.map((v) => ({ y: v.value, color: v.color })) }],
            format: VALUE_FORMATS.score, axisSuffix: '', baseline: 0.5,
            min: Math.min(0.48, Math.min(...variants.map((v) => v.value)) - 0.01),
          })} />
        </Grid>
      )}
    </Grid>
  );
}

function CarryOver({ result, coins, order }) {
  const trainBars = result.split.selection?.bars || result.split.in_sample.bars;
  const testBars = result.split.out_of_sample.bars;
  const perDay = (total, bars) => { const g = dailyGrowth(total, bars); return g === null ? null : g * 100; };
  return (
    <>
      <SectionTitle title="Does what they learned carry over to the week they never saw?"
        note="Average return per day of the lag strategy under paper fills: on the period the models were fitted to, and on the test week. A large drop means the models memorised their training data." />
      <Chart options={groupedBarOptions({
        categories: order,
        series: [
          { name: 'Training period', color: CHART_COLORS.context, values: order.map((s) => perDay(coins[s].is_lag_return, trainBars)) },
          { name: 'Test week', color: CHART_COLORS.accent, values: order.map((s) => perDay(coins[s].lag.total_return, testBars)) },
        ],
      })} />
    </>
  );
}

function ModelTable({ coins, order, colors }) {
  const share = (v) => pct(v, 0, false);
  return (
    <DataTable
      columns={[
        'Coin', 'Entry AUC', 'Entry picks right', 'All minutes (entry)', 'Entry picks', 'Hold AUC', 'Hold picks right',
        'All minutes (hold)', 'Hold picks', 'Leans on leader', 'Training rows',
      ]}
    >
      {order.map((symbol) => {
        const { entry, hold } = coins[symbol].model;
        return (
          <TableRow key={symbol} hover>
            <TableCell>
              <Swatch color={colors[symbol]} />
              {symbol}
              {coins[symbol].group === 'reference' && (
                <Typography component="span" variant="caption" color="text.secondary"> reference</Typography>
              )}
            </TableCell>
            <TableCell align="right">{num(entry.auc, 3)}</TableCell>
            <TableCell align="right">{share(entry.precision)}</TableCell>
            <TableCell align="right">{share(entry.base_rate)}</TableCell>
            <TableCell align="right">{share(entry.predicted_rate)}</TableCell>
            <TableCell align="right">{num(hold.auc, 3)}</TableCell>
            <TableCell align="right">{share(hold.precision)}</TableCell>
            <TableCell align="right">{share(hold.base_rate)}</TableCell>
            <TableCell align="right">{share(hold.predicted_rate)}</TableCell>
            <TableCell align="right">{share(leaderShare(entry.importance))}</TableCell>
            <TableCell align="right">{intFmt(entry.n_train)}</TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

/** What the entry and hold models of one regime learned, scored on the test week. */
function ModelQuality({ result, config }) {
  const base = result.baseline;
  const coins = base.coins || {};
  const order = Object.keys(coins);
  const small = smallCaps(coins);
  const colors = coinColors(order);
  const leader = base.leader || config.leader;
  const refs = order.filter((s) => !small.includes(s));
  const across = (list, kind, key) => mean(list.map((s) => coins[s].model[kind][key]));
  const trained = order.length * (config.grid.entry.length + config.grid.hold.length);
  const detailed = order.some((s) => coins[s].model.entry.calibration);

  const tiles = [
    { label: 'Entry model AUC', value: num(across(small, 'entry', 'auc'), 3),
      note: refs.length ? `small caps; ${refs.join(' and ')}: ${num(across(refs, 'entry', 'auc'), 3)}` : 'small caps; 0.5 is a coin flip' },
    { label: 'Hold model AUC', value: num(across(small, 'hold', 'auc'), 3),
      note: refs.length ? `small caps; ${refs.join(' and ')}: ${num(across(refs, 'hold', 'auc'), 3)}` : 'small caps; 0.5 is a coin flip' },
    { label: 'Entry picks that came true', value: pct(across(small, 'entry', 'precision'), 0, false),
      note: `${pct(across(small, 'entry', 'base_rate'), 0, false)} of all minutes beat the threshold` },
    { label: 'Minutes the entry model picks', value: pct(across(small, 'entry', 'predicted_rate'), 0, false),
      note: 'it stays out of the rest' },
    { label: 'Minutes the hold model keeps', value: pct(across(small, 'hold', 'predicted_rate'), 0, false),
      note: `${pct(across(small, 'hold', 'base_rate'), 0, false)} of all minutes beat its threshold` },
    { label: 'Models trained', value: intFmt(trained),
      note: `${intFmt(coins[order[0]].model.entry.n_train)} rows each, ${num(base.fit_seconds, 1)} s in all` },
  ];

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        Trained on {intFmt(result.split.in_sample.bars)} one-minute bars ({result.split.in_sample.start} to{' '}
        {result.split.in_sample.end} UTC) and scored on the {intFmt(result.split.out_of_sample.bars)} bars of the test week
        that follows. Each coin has an <strong>entry</strong> model, asking whether the next minute&apos;s return will
        exceed {thr(base.best.entry)}, and a <strong>hold</strong> model asking the same for {thr(base.best.hold)}.
        Inputs: {(base.features || []).map((name) => featureLabel(name, leader)).join(', ')}.
      </Typography>
      <TileRow tiles={tiles} />
      <Scores coins={coins} order={order} />
      <Confidence coins={coins} small={small} />
      <Sources result={result} coins={coins} order={order} small={small} leader={leader} />
      {!detailed && (
        <Alert severity="info" sx={{ mt: 2 }}>
          This run was made with an earlier engine version. Run it again to see how well calibrated the models are,
          which input they rely on and how the control models score.
        </Alert>
      )}
      <CarryOver result={result} coins={coins} order={order} />
      <SectionTitle title="Per coin" note="Scores on the test week. “Picks” are minutes in which a model’s probability was above one half." />
      <ModelTable coins={coins} order={order} colors={colors} />
    </Box>
  );
}

export default ModelQuality;
