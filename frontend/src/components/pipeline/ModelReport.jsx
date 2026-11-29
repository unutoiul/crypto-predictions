import { Alert, Grid, TableCell, TableRow } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions, xyOptions } from '../../theme/charts';
import { intFmt, num, pct } from '../../utils/format';
import { barsToTime } from '../../utils/pipeline';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionTitle from '../common/SectionTitle';
import { Delta, TileRow } from '../common/values';
import { EdgeChip, SideChip } from './shared';

const monthOf = (ms) => new Date(ms).toISOString().slice(0, 7);
const whole = (value) => `${value.toFixed(0)}%`;
const TOP_INPUTS = 10;

/** What a percentage on the live screen is worth: the model's unseen forecasts against what happened. */
function ModelReport({ info, timeframe, rules, costBps }) {
  const groups = info.groups;
  const paid = groups.filter((group) => group.edge);
  const span = [Math.min(...groups.map((g) => g.p_mean)), Math.max(...groups.map((g) => g.p_mean))].map((v) => v * 100);
  const inputs = info.importance.slice(0, TOP_INPUTS);
  return (
    <>
      <Alert severity={paid.length ? 'success' : 'warning'} sx={{ mb: 2 }}>
        {paid.length
          ? `Forecasts in ${paid.length} of ${groups.length} groups paid after costs on months the model had not seen.`
          : `The model ranks cases ${info.auc > 0.52 ? 'a little' : 'no'} better than a coin flip (skill ${num(info.auc, 3)}; 0.50 is chance), and no group of its forecasts paid after costs. The live screen shows the percentages as they turned out here, which is close to 50%.`}
      </Alert>
      <TileRow tiles={[
        { label: 'Model skill (AUC)', value: num(info.auc, 3), note: '0.50 is a coin flip' },
        { label: 'Cases scored', value: intFmt(info.scored), note: 'each by a model trained on earlier months only' },
        { label: 'Coin went Bitcoin’s way', value: pct(info.follow_rate, 0, false), note: `${rules.ref_horizon} bars on (${barsToTime(timeframe, rules.ref_horizon)})` },
        { label: 'Coin rose', value: pct(info.up_rate, 0, false), note: 'of the scored cases' },
        { label: 'Typical move by then', value: `±${pct(info.typical_ref_move, 2, false)}`, note: `costs are ${pct(costBps / 1e4, 2, false)}` },
      ]} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Does a higher percentage mean a rise more often?"
            note="Unseen forecasts in ten equal groups, most bearish on the left. If the percentages were exact the dots would sit on the grey line." />
          <Chart options={xyOptions({
            series: [
              { name: 'If the percentages were exact', kind: 'reference', points: [[span[0], span[0]], [span[1], span[1]]] },
              { name: 'What the live screen shows', color: CHART_COLORS.alternate, points: info.calibration.p.map((p, i) => [p * 100, info.calibration.rate[i] * 100]) },
              { name: 'What happened', color: CHART_COLORS.accent, kind: 'dots', points: groups.map((g) => [g.p_mean * 100, g.up_rate * 100]) },
            ],
            x: { title: 'Probability of a rise the model gave', suffix: '%', format: whole },
            y: { title: 'How often the coin rose', suffix: '%', format: whole },
          })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="What trading each group returned"
            note={`Average result per trade after costs, held ${rules.ref_horizon} bars: the bearish half sold, the bullish half bought.`} />
          <Chart options={groupedBarOptions({
            categories: groups.map((g) => whole(g.p_mean * 100)),
            series: [{
              name: 'Per trade, after costs', color: CHART_COLORS.accent,
              values: groups.map((g) => ({ y: g.net * 100, color: g.net >= 0 ? CHART_COLORS.accent : CHART_COLORS.negative })),
            }],
            format: VALUE_FORMATS.signedPercent2, vertical: true, labels: false, axisTitle: 'Probability of a rise the model gave',
          })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="What the model looks at" note={`Share of what it learned that came from each input (the ${inputs.length} largest of ${info.importance.length}).`} />
          <Chart options={groupedBarOptions({
            categories: inputs.map((item) => item.label),
            series: [{ name: 'Share', color: CHART_COLORS.accent, values: inputs.map((item) => item.share * 100) }],
            format: VALUE_FORMATS.percent, min: 0,
          })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Skill month by month" note="Each test month is scored by a model trained only on what came before it." />
          <Chart options={xyOptions({
            categories: info.folds.map((fold) => monthOf(fold.start_ms)),
            series: [{ name: 'Skill (AUC)', color: CHART_COLORS.accent, points: info.folds.map((fold, i) => [i, fold.auc]), markers: true }],
            x: { title: 'Test month' },
            y: { title: 'Skill (AUC)', format: VALUE_FORMATS.score, mark: { value: 0.5, label: 'coin flip' } },
          })} />
        </Grid>
      </Grid>
      <SectionTitle title="The ten groups" note="A group has a tested edge when trading it paid with room over the cost, reliably, in most test months." />
      <DataTable columns={[{ label: 'Probability of a rise', align: 'left' }, { label: 'Traded as', align: 'left' }, 'Cases', 'Coin rose',
        'Average move', 'After costs, per trade', 'Reliability', 'Months in profit', { label: 'Verdict', align: 'left' }]}>
        {groups.map((group) => (
          <TableRow key={group.index} hover>
            <TableCell>{whole(group.p_lo * 100)} to {whole(group.p_hi * 100)}</TableCell>
            <TableCell><SideChip side={group.side} variant="outlined" /></TableCell>
            <TableCell align="right">{intFmt(group.n)}</TableCell>
            <TableCell align="right">{pct(group.up_rate, 0, false)}</TableCell>
            <TableCell align="right"><Delta value={group.move} digits={2} /></TableCell>
            <TableCell align="right"><Delta value={group.net} digits={2} /></TableCell>
            <TableCell align="right">{num(group.t_stat, 1)}</TableCell>
            <TableCell align="right">{group.months ? `${Math.round((group.months_positive || 0) * group.months)} of ${group.months}` : '–'}</TableCell>
            <TableCell><EdgeChip edge={group.edge} /></TableCell>
          </TableRow>
        ))}
      </DataTable>
    </>
  );
}

export default ModelReport;
