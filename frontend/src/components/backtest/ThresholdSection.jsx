import { Grid, Typography } from '@mui/material';
import { CHART_COLORS, xyOptions } from '../../theme/charts';
import { num, pct, thr } from '../../utils/format';
import Chart from '../common/Chart';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { StatTile } from '../common/values';
import ThresholdGrid from './ThresholdGrid';

const whole = (v) => `${v > 0 ? '+' : ''}${v.toFixed(0)}%`;

/** The entry / hold threshold search, and whether its winner was a lucky pick. */
function ThresholdSection({ base }) {
  const tested = new Map(base.oos_grid.map((row) => [`${row.entry}|${row.hold}`, row.mean_return]));
  const points = base.grid.map((row) => ({
    x: row.mean_return * 100,
    y: tested.get(`${row.entry}|${row.hold}`) * 100,
    name: `entry ${thr(row.entry)}, hold ${thr(row.hold)}`,
    chosen: row.entry === base.best.entry && row.hold === base.best.hold,
  }));
  const { dsr, pbo } = base;
  return (
    <SectionCard
      title="Thresholds and overfitting checks"
      subtitle={`${base.grid.length} entry / hold pairs were tried on the training period and the best one was kept. Trying many settings and keeping the winner is how backtests fool people, so the winner is checked against the test week.`}
    >
      <Grid container spacing={3}>
        <Grid item xs={12} md={6}>
          <SectionTitle title="Threshold search, in-sample" note="Mean cumulative return of the small caps for every entry / hold pair." />
          <ThresholdGrid table={base.grid} best={base.best} />
        </Grid>
        <Grid item xs={12} md={6}>
          <SectionTitle title="The same pairs, out-of-sample"
            note={`The selected pair ranks ${base.oos_rank_of_selected} of ${base.oos_grid.length} out-of-sample.`} />
          <ThresholdGrid table={base.oos_grid} best={base.best} showLegend={false} />
        </Grid>
        <Grid item xs={12} md={6}>
          <SectionTitle title="Do the pairs that won in training also win in the test week?"
            note="One dot per pair. Dots rising from left to right mean the training ranking held up." />
          <Chart options={xyOptions({
            series: [
              { name: 'Other pairs', kind: 'dots', color: CHART_COLORS.context, points: points.filter((p) => !p.chosen) },
              { name: 'Selected pair', kind: 'dots', color: CHART_COLORS.accent, radius: 6, points: points.filter((p) => p.chosen) },
            ],
            x: { title: 'Return in training', suffix: '%', format: whole },
            y: { title: 'Return in the test week', suffix: '%', format: whole, mark: { value: 0 } },
            pointLabel: (point) => point.name,
          })} />
        </Grid>
        <Grid item xs={12} md={6}>
          <SectionTitle title="Was the winner luck?" />
          <Grid container spacing={1.5}>
            <Grid item xs={6}>
              <StatTile label="Sharpe ratio (annualised)" value={num(dsr.sharpe_annual, 1)}
                note="of the selected pair over the test week" />
            </Grid>
            <Grid item xs={6}>
              <StatTile label="What luck alone would reach" value={num(dsr.threshold_annual, 1)}
                note={`the best Sharpe expected from ${dsr.n_trials} tries with no real edge`} />
            </Grid>
            <Grid item xs={6}>
              <StatTile label="Rank in the test week" value={`${base.oos_rank_of_selected} of ${base.oos_grid.length}`}
                note="the selected pair among all pairs tried" />
            </Grid>
            <Grid item xs={6}>
              <StatTile label="Winner lost money" value={pct(pbo.prob_oos_loss, 0, false)}
                note={`of ${pbo.n_splits} ways to split the week: the pair that won on one part ended below zero on the rest`} />
            </Grid>
          </Grid>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
            The Deflated Sharpe Ratio and PBO at the top summarise these numbers. They say the result is not a lucky
            threshold. They do not say it can be traded: they use the same paper fills as the headline return.
          </Typography>
        </Grid>
      </Grid>
    </SectionCard>
  );
}

export default ThresholdSection;
