import { memo } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Grid, TableCell, TableRow, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import AutorenewIcon from '@mui/icons-material/Autorenew';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions, xyOptions } from '../../theme/charts';
import { countdown, intFmt, num, pct, price, utcDateTime } from '../../utils/format';
import { conviction, horizonLabel } from '../../utils/desk';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta, TileRow } from '../common/values';

const SIGNAL = {
  edge: { long: { label: 'Long: tested edge', color: 'success' }, short: { label: 'Short: tested edge', color: 'error' } },
  weak: { long: { label: 'Long: weak', color: 'default' }, short: { label: 'Short: weak', color: 'default' } },
};
const whole = (v) => `${v.toFixed(0)}%`;

/** Probability of a rise as a bar that grows from the middle: right for up, left for down. */
function OddsBar({ value }) {
  const lean = Math.min(Math.abs(value - 0.5) * 2, 1) * 50;   // percent of the track, from the centre
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, justifyContent: 'flex-end' }}>
      <Box sx={{ position: 'relative', width: 96, height: 8, borderRadius: 4, bgcolor: 'divider' }}
        role="img" aria-label={`${pct(value, 0, false)} up`}>
        <Box sx={{ position: 'absolute', top: 0, bottom: 0, left: '50%', width: '1px', bgcolor: 'text.disabled' }} />
        <Box sx={{
          position: 'absolute', top: 0, bottom: 0, borderRadius: 4,
          bgcolor: value >= 0.5 ? 'chart.accent' : 'chart.negative',
          left: value >= 0.5 ? '50%' : `${50 - lean}%`, width: `${lean}%`,
        }} />
      </Box>
      <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums', minWidth: 118, textAlign: 'right' }}>
        {pct(value, 0, false)} up · {pct(1 - value, 0, false)} down
      </Typography>
    </Box>
  );
}

function verdictOf(check, cost) {
  const edges = check.buckets.filter((row) => row.edge);
  const best = check.buckets.reduce((a, b) => (Math.abs(b.mean_move || 0) > Math.abs(a.mean_move || 0) ? b : a));
  if (edges.length === 0) {
    return {
      severity: 'warning',
      title: 'No tested edge at this horizon',
      text: `The model ranks direction slightly better than a coin flip (AUC ${num(check.auc, 3)}; 0.5 is chance), but that is `
        + `not enough to trade on: after the ${pct(cost, 2, false)} a round trip costs, no group of forecasts made money `
        + `reliably across the test months. Its most extreme group was followed by an average move of ${pct(best.mean_move, 2)}. `
        + 'Read the probabilities as context, not as a reason to enter.',
    };
  }
  const parts = ['long', 'short'].filter((side) => check.signals[side]).map((side) => {
    const signals = check.signals[side];
    const rows = edges.filter((row) => row.side === side);
    const months = signals.folds.filter((fold) => fold.net !== null);
    const where = side === 'long'
      ? `a probability of a rise above ${pct(Math.min(...rows.map((row) => row.p_lo)), 0, false)}`
      : `a probability of a rise below ${pct(Math.max(...rows.map((row) => row.p_hi)), 0, false)}`;
    return `Forecasts with ${where} were right ${pct(signals.hit_rate, 0, false)} of the time and returned `
      + `${pct(signals.net, 2)} a trade after costs when traded ${side}, with a profit in `
      + `${months.filter((fold) => fold.net > 0).length} of ${months.length} test months.`;
  });
  return {
    severity: 'success',
    title: `A tested edge in the most ${edges[0].side === 'long' ? 'bullish' : 'bearish'} forecasts only `
      + `(${edges.length} of ${check.buckets.length} confidence groups)`,
    text: `${parts.join(' ')} Coins marked “tested edge” in the table are in such a group now; most hours none is. `
      + 'The test covers only coins that are heavily traded today, which flatters past long results: treat the edge as '
      + 'smaller than measured, and judge it by the record since training at the bottom of the page.',
  };
}

function Charts({ check, cost }) {
  const filled = check.buckets.filter((row) => row.n > 0);
  const calibration = check.calibration;
  const points = calibration.count
    .map((count, k) => ({ count, x: calibration.mean_predicted[k] * 100, y: calibration.positive_rate[k] * 100 }))
    .filter((p) => p.count >= check.rows * 0.002);
  const sides = ['long', 'short'].filter((side) => check.signals[side]);
  const moves = filled.map((row) => row.mean_move * 100);
  return (
    <Grid container spacing={3}>
      <Grid item xs={12} lg={7}>
        <SectionTitle title="Did the confident forecasts move enough to pay?"
          note="Average move that followed, for forecasts sorted from most bearish (left) to most bullish (right). A group pays only if its bar reaches past the cost line on its side." />
        <Chart options={groupedBarOptions({
          categories: filled.map((row) => whole(row.p_mean * 100)),
          series: [{
            name: 'Average move that followed', color: CHART_COLORS.context,
            values: filled.map((row) => ({ y: row.mean_move * 100, color: row.edge ? CHART_COLORS.accent : CHART_COLORS.context })),
          }],
          format: VALUE_FORMATS.signedPercent2, vertical: true, labels: false, height: 300,
          axisTitle: 'Model’s probability of a rise',
          // both cost lines stay in view even when every bar is smaller than the cost
          min: Math.min(-1.3 * cost * 100, ...moves), max: Math.max(1.3 * cost * 100, ...moves),
          marks: [{ value: cost * 100, label: 'cost of a long' }, { value: -cost * 100, label: 'cost of a short' }],
        })} />
      </Grid>
      <Grid item xs={12} lg={5}>
        <SectionTitle title="When the model says 55%, does the price rise 55% of the time?"
          note="On the grey line the stated probability is exactly right." />
        <Chart options={xyOptions({
          series: [
            { kind: 'reference', name: 'Perfectly calibrated', points: [[20, 20], [80, 80]] },
            { name: 'Model', color: CHART_COLORS.accent, markers: true, points: points.map((p) => [p.x, p.y]) },
          ],
          x: { title: 'Model’s probability of a rise', suffix: '%', format: whole, min: 20, max: 80, tick: 10 },
          y: { title: 'Share that rose', suffix: '%', format: whole, min: 20, max: 80, tick: 10 },
          height: 300,
        })} />
      </Grid>
      {sides.length > 0 && (
        <Grid item xs={12}>
          <SectionTitle title="Did the signals pay in every kind of market?"
            note="Average result per trade after costs, for each test month, of the forecasts that count as signals. An edge that lives in a few months only is a bet on those months coming back." />
          <Chart options={groupedBarOptions({
            categories: check.signals[sides[0]].folds.map((fold) => new Date(fold.start_ms).toISOString().slice(0, 7)),
            series: sides.map((side) => ({
              name: side === 'long' ? 'Long signals' : 'Short signals',
              color: side === 'long' ? CHART_COLORS.accent : CHART_COLORS.alternate,
              values: check.signals[side].folds.map((fold) => (fold.net === null ? null : fold.net * 100)),
            })),
            format: VALUE_FORMATS.signedPercent2, vertical: true, labels: false, height: 280, axisTitle: 'Test month',
          })} />
        </Grid>
      )}
    </Grid>
  );
}

/** Direction forecasts for every coin at one horizon, with the test that says whether to trust them. */
function ForecastPanel({ forecast, horizon, onHorizon, selected, onSelect, busy, onRetrain }) {
  const key = String(horizon);
  const check = forecast.validation[key];
  const cost = forecast.cost_bps / 1e4;
  const verdict = verdictOf(check, cost);
  const buckets = check.buckets.length;
  const record = forecast.record[key];
  const aucs = check.folds.map((fold) => fold.auc);

  const rows = forecast.forecasts
    .filter((item) => item.horizons[key])
    .map((item) => ({ ...item, now: item.horizons[key], where: conviction(item.horizons[key].bucket, item.horizons[key].side, buckets) }))
    .sort((a, b) => (a.now.status === 'edge' ? 0 : 1) - (b.now.status === 'edge' ? 0 : 1) || a.where.rank - b.where.rank);

  const tiles = [
    { label: 'Model skill (AUC)', value: num(check.auc, 3), note: `0.5 is a coin flip; ${num(Math.min(...aucs), 2)} to ${num(Math.max(...aucs), 2)} across ${aucs.length} test months` },
    { label: 'Forecasts tested', value: intFmt(check.rows), note: 'each made by a model that had not seen that month' },
    { label: 'Groups that paid', value: `${check.buckets.filter((row) => row.edge).length} of ${buckets}`, note: 'after costs, reliably' },
    { label: 'Typical move', value: `±${pct(check.typical_move, 2, false)}`, note: `${horizonLabel(horizon).toLowerCase()}, any coin` },
    { label: 'Round-trip cost assumed', value: pct(cost, 2, false), note: 'two taker fees and the spread' },
    { label: 'Signals since training', value: intFmt(record.signals),
      note: record.signals ? `${pct(record.hit_rate, 0, false)} right, ${pct(record.net, 2)} a trade after costs` : `${intFmt(record.scored)} forecasts scored, none confident enough` },
  ];

  return (
    <SectionCard
      title="Direction forecasts"
      subtitle="For each coin: the model’s probability that the price is higher at the end of the horizon, the size of move to expect, and whether forecasts this confident paid after costs when tested on months the model had not seen."
      actions={(
        <Tooltip arrow title="Download the latest hours, test again and train new models. Takes about ten minutes and starts a new record.">
          <span>
            <Button variant="outlined" onClick={onRetrain} disabled={busy}
              startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <AutorenewIcon />}>
              {busy ? 'Retraining…' : 'Retrain'}
            </Button>
          </span>
        </Tooltip>
      )}
    >
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mb: 2 }}>
        <ToggleButtonGroup size="small" exclusive value={horizon} onChange={(event, next) => next && onHorizon(next)}
          aria-label="Forecast horizon">
          {forecast.horizons.map((hours) => (
            <ToggleButton key={hours} value={hours} sx={{ textTransform: 'none', px: 2 }}>{horizonLabel(hours)}</ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Typography variant="body2" color="text.secondary">
          As of {utcDateTime(forecast.as_of_ms)} (last closed hour) · next update in {countdown(forecast.next_update_ms)}
        </Typography>
      </Box>

      <Alert severity={verdict.severity} sx={{ mb: 2 }}>
        <Typography variant="subtitle2">{verdict.title}</Typography>
        <Typography variant="body2">{verdict.text}</Typography>
      </Alert>
      <TileRow tiles={tiles} />

      <SectionTitle title={`${horizonLabel(horizon)}, coin by coin`}
        note="Most confident first. Select a coin to plan a trade below." />
      <DataTable
        columns={['Coin', 'Price', { label: 'Up or down', align: 'right' }, 'Typical move', { label: 'Conviction', align: 'left' },
          'Rose in the test', 'Paid in the test', { label: 'Signal', align: 'right' }]}
        maxHeight={460}
      >
        {rows.map(({ symbol, price: last, now, where }) => (
          <TableRow key={symbol} hover selected={symbol === selected} onClick={() => onSelect(symbol)} sx={{ cursor: 'pointer' }}>
            <TableCell sx={{ fontWeight: symbol === selected ? 600 : 400 }}>{symbol}</TableCell>
            <TableCell align="right">{price(last)}</TableCell>
            <TableCell align="right"><OddsBar value={now.p_up} /></TableCell>
            <TableCell align="right">±{pct(now.expected_move, 2, false)}</TableCell>
            <TableCell>{where.text}</TableCell>
            <TableCell align="right">{pct(now.bucket_up_rate, 0, false)}</TableCell>
            <TableCell align="right"><Delta value={now.bucket_net} digits={2} /></TableCell>
            <TableCell align="right">
              {SIGNAL[now.status]
                ? <Chip size="small" label={SIGNAL[now.status][now.side].label} color={SIGNAL[now.status][now.side].color}
                  variant={now.status === 'edge' ? 'filled' : 'outlined'} />
                : <Typography variant="caption" color="text.secondary">no edge</Typography>}
            </TableCell>
          </TableRow>
        ))}
      </DataTable>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        “Rose in the test” and “Paid in the test” describe every tested forecast as confident as this one: how often
        the price rose, and what trading it (long if bullish, short if bearish) returned per trade after costs.
        {check.band_coverage !== null && ` In the test, ${pct(check.band_coverage, 0, false)} of moves stayed within the typical move.`}
        {' '}Forecasts are fixed when an hour closes: the later in the hour you act, the more the price has already moved.
      </Typography>

      <Charts check={check} cost={cost} />
    </SectionCard>
  );
}

// redrawn only when its own inputs change, not on every tick of a running job
export default memo(ForecastPanel);
