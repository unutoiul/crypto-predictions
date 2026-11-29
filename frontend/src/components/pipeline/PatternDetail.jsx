import { Grid, Typography } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions, xyOptions } from '../../theme/charts';
import { intFmt, num, pct } from '../../utils/format';
import { SIDE, barsToTime, entryText } from '../../utils/pipeline';
import Chart from '../common/Chart';
import SectionTitle from '../common/SectionTitle';
import { TileRow } from '../common/values';

const monthOf = (ms) => new Date(ms).toISOString().slice(0, 7);
const signed = (value) => ({ y: value * 100, color: value >= 0 ? CHART_COLORS.accent : CHART_COLORS.negative });

/** One pattern up close: the move that followed it, and its result month by month and coin by coin. */
function PatternDetail({ row, rules, costBps, delay }) {
  const { oos } = row;
  const path = [[0, 0], ...rules.horizons.map((bars, i) => [bars, row.moves[i]])]
    .filter((point) => point[1] !== null).map(([x, y]) => [x, y * 100]);
  const coins = Object.entries(row.by_coin).sort((a, b) => b[1].net - a[1].net);
  const side = SIDE[row.side];
  return (
    <>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        {row.description} In each test month it is traded in the direction that paid on its earlier cases
        {side ? ` (over the whole period: ${side.label})` : ''}, entered {entryText(delay)} and held for{' '}
        {rules.ref_horizon} bars ({barsToTime(row.timeframe, rules.ref_horizon)}), with {pct(costBps / 1e4, 2, false)} taken
        off every trade for costs.
      </Typography>
      <TileRow tiles={[
        { label: 'Cases', value: intFmt(row.n), note: `${num(row.per_day, 1)} a day over the whole period` },
        { label: 'Trades on unseen months', value: intFmt(oos.n), note: `on ${intFmt(oos.days)} days` },
        { label: 'Direction right', value: pct(row.hit_rate, 0, false), note: 'before costs' },
        { label: 'Before costs, per trade', value: oos.n ? pct(oos.net + costBps / 1e4, 3) : '–', note: 'what the pattern itself is worth' },
        { label: 'After costs, per trade', value: pct(oos.net, 2), note: `${pct(oos.win_rate, 0, false)} of trades made money` },
        { label: 'Reliability', value: oos.n ? num(oos.t_stat, 1) : '–', note: `${rules.t_min} is the bar` },
        { label: 'Months in profit', value: oos.months ? `${Math.round((oos.months_positive || 0) * oos.months)} of ${oos.months}` : '–',
          note: `${Math.round(rules.months_positive_min * 100)}% are required` },
      ]} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="The move that followed" note="Average move of the coin after the entry, over every case in the period." />
          <Chart options={xyOptions({
            series: [{ name: 'Average move', color: CHART_COLORS.accent, points: path, markers: true }],
            x: { title: 'Bars after the entry', tick: 6, min: 0 },
            y: { title: 'Average move', suffix: '%', format: VALUE_FORMATS.signedPercent2, mark: { value: 0 } },
          })} />
        </Grid>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="Month by month" note="Average result per trade after costs in each test month." />
          {row.by_month.length ? (
            <Chart options={groupedBarOptions({
              categories: row.by_month.map((month) => monthOf(month.start_ms)),
              series: [{ name: 'Per trade, after costs', color: CHART_COLORS.accent, values: row.by_month.map((month) => signed(month.net)) }],
              format: VALUE_FORMATS.signedPercent2, vertical: true, labels: false,
            })} />
          ) : <Typography variant="body2" color="text.secondary">Too few earlier cases to trade any test month.</Typography>}
        </Grid>
        <Grid item xs={12} lg={4}>
          <SectionTitle title="Coin by coin" note="Average result per trade after costs on the test months." />
          {coins.length ? (
            <Chart options={groupedBarOptions({
              categories: coins.map(([coin]) => coin),
              series: [{ name: 'Per trade, after costs', color: CHART_COLORS.accent, values: coins.map(([, stats]) => signed(stats.net)) }],
              format: VALUE_FORMATS.signedPercent2,
            })} />
          ) : <Typography variant="body2" color="text.secondary">No trades on the test months.</Typography>}
        </Grid>
      </Grid>
    </>
  );
}

export default PatternDetail;
