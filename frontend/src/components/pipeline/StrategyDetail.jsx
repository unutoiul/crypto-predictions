import { Alert, Grid, Typography } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions, lineOptions } from '../../theme/charts';
import { SHARE_EDGES } from '../../theme/heat';
import { intFmt, num, pct } from '../../utils/format';
import { SIDE, barsToTime, entryText, times } from '../../utils/pipeline';
import Chart from '../common/Chart';
import HeatGrid from '../common/HeatGrid';
import SectionTitle from '../common/SectionTitle';
import { TileRow } from '../common/values';
import { levelMove } from './StrategyTable';

const monthOf = (ms) => new Date(ms).toISOString().slice(0, 7);
const signed = (value) => ({ y: value * 100, color: value >= 0 ? CHART_COLORS.accent : CHART_COLORS.negative });
const asShare = (value) => `${Math.round(value * 100)}%`;
const whole = (value) => `${value.toFixed(0)}%`;

/** The plan in the words a trader would use for it. */
export function planText(item, weights, settings) {
  const { ladder, typical } = item;
  const level = (distance, isStop) => pct(levelMove(item, distance, isStop), 2);
  const share = weights.map((w) => `${Math.round(w * 100)}%`);
  return `${SIDE[item.side].label} ${entryText(settings)}. Stop at ${level(typical.stop, true)} from the entry `
    + `(${times(ladder.stop_x)} the coin's typical move over the ${barsToTime(item.timeframe, ladder.hold_bars)} the trade may last). `
    + `Close ${share[0]} at ${level(typical.targets[0])}, ${share[1]} at ${level(typical.targets[1])} and ${share[2]} at ${level(typical.targets[2])}. `
    + (ladder.breakeven ? 'Once the first target is reached the stop moves to the entry. ' : 'The stop stays where it is. ')
    + `Whatever is left is closed after ${ladder.hold_bars} bars. `
    + (ladder.min_confidence > 0
      ? `Only cases the model backs with at least ${Math.round(ladder.min_confidence * 100)}% are taken.`
      : 'Every case of the pattern is taken.')
    + ' The percentages are for a coin with this pattern’s typical move; live, each coin gets its own.';
}

function ends(stats) {
  return [stats.tp_rates[0], stats.tp_rates[1], stats.tp_rates[2], stats.stop_rate, stats.even_rate, stats.time_rate]
    .map((rate) => (rate === null ? null : rate * 100));
}

/** One strategy up close: its trade plan, and what the walk-forward test of it looked like. */
function StrategyDetail({ item, strategy }) {
  const { oos, in_sample: fitted } = item;
  const weights = strategy.settings.ladder.weights;
  const cost = strategy.settings.cost_bps / 1e4;
  const coins = Object.entries(oos.by_coin).sort((a, b) => b[1].net - a[1].net);
  const curve = oos.equity || [];
  return (
    <>
      <Typography variant="body2" sx={{ mb: 2 }}>{planText(item, weights, strategy.settings)}</Typography>
      {oos.n === 0 ? (
        <Alert severity="warning" sx={{ mb: 2 }}>
          In none of the {oos.months_tested} test months did any plan have a profit behind it on the months before, so
          nothing was traded. Picked with hindsight on the whole period, the best plan made {pct(fitted.net, 2)} a trade.
        </Alert>
      ) : (
        <Alert severity={item.edge ? 'success' : 'warning'} sx={{ mb: 2 }}>
          {item.edge ? 'Tested edge. ' : 'No tested edge. '}
          Picked with hindsight on the whole period, the best plan made {pct(fitted.net, 2)} a trade. Picked each month
          from the months before and traded on that month, it made {pct(oos.net, 2)} a trade over {intFmt(oos.n)} trades.
          The second number is the one that counts{item.edge ? '.' : `: the first is what a search over ${intFmt(strategy.settings.plans)} plans finds in any data.`}
        </Alert>
      )}
      <TileRow tiles={[
        { label: 'Trades on unseen months', value: intFmt(oos.n), note: oos.per_day ? `${num(oos.per_day, 1)} a day` : '' },
        { label: 'Trades won', value: pct(oos.win_rate, 0, false), note: `average win ${pct(oos.avg_win, 2)}, loss ${pct(oos.avg_loss, 2)}` },
        { label: 'After costs, per trade', value: pct(oos.net, 2), note: `costs ${pct(cost, 2, false)} a round trip` },
        { label: 'Profit factor', value: num(oos.profit_factor, 2), note: 'gains divided by losses; above 1 pays' },
        { label: 'Reliability', value: oos.n ? num(oos.t_stat, 1) : '–', note: `${strategy.rules.t_min} is the bar` },
        { label: 'Months traded', value: `${oos.months_traded} of ${oos.months_tested}`,
          note: oos.same_plan_share === null ? '' : `the final plan in ${pct(oos.same_plan_share, 0, false)} of them` },
      ]} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={7}>
          <SectionTitle title="Trade by trade, unseen months"
            note="Running total of the results after costs, every trade with the same stake, in percent of one stake." />
          {curve.length > 1 ? (
            <Chart options={lineOptions({
              ts: curve.map((point) => point[0]),
              series: [{ name: 'Running total', color: CHART_COLORS.accent, values: curve.map((point) => point[1] * 100) }],
              decimals: 1,
            })} />
          ) : <Typography variant="body2" color="text.secondary">No trades to draw.</Typography>}
        </Grid>
        <Grid item xs={12} lg={5}>
          <SectionTitle title="How the trades went" note="Share of trades that reached each level or ended that way." />
          <Chart options={groupedBarOptions({
            categories: ['Target 1 reached', 'Target 2 reached', 'Target 3 reached', 'Stopped at the stop', 'Stopped at the entry', 'Time ran out'],
            series: [
              { name: 'Unseen months', color: CHART_COLORS.accent, values: oos.n ? ends(oos) : [] },
              { name: 'Whole period, plan picked with hindsight', color: CHART_COLORS.context, values: ends(fitted) },
            ],
            format: whole, min: 0,
          })} />
        </Grid>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="Month by month" note="Average result per trade after costs in each traded test month." />
          {oos.by_month.length ? (
            <Chart options={groupedBarOptions({
              categories: oos.by_month.map((month) => monthOf(month.start_ms)),
              series: [{ name: 'Per trade, after costs', color: CHART_COLORS.accent, values: oos.by_month.map((month) => signed(month.net)) }],
              format: VALUE_FORMATS.signedPercent2, vertical: true, labels: false,
            })} />
          ) : <Typography variant="body2" color="text.secondary">No month was traded.</Typography>}
        </Grid>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="Coin by coin" note="Average result per trade after costs on the unseen months." />
          {coins.length ? (
            <Chart options={groupedBarOptions({
              categories: coins.map(([coin]) => coin),
              series: [{ name: 'Per trade, after costs', color: CHART_COLORS.accent, values: coins.map(([, stats]) => signed(stats.net)) }],
              format: VALUE_FORMATS.signedPercent2,
            })} />
          ) : <Typography variant="body2" color="text.secondary">No trades.</Typography>}
        </Grid>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="Other stops and first targets"
            note="Result per trade over the whole period when only the stop and the first target change. A plan worth trusting sits on a plateau, not on a lone peak." />
          <HeatGrid corner="stop \ target 1"
            columns={item.surface.targets.map((value) => times(value))}
            rows={item.surface.stops.map((value, i) => ({ key: String(value), label: `Stop ${times(value)}`, values: item.surface.net[i] }))}
            format={(value) => pct(value, 2)} edges={SHARE_EDGES}
            legend={{ format: asShare, suffix: 'of the largest value', negativeLabel: 'a loss' }} />
        </Grid>
      </Grid>
    </>
  );
}

export default StrategyDetail;
