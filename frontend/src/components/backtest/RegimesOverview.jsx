import { Grid } from '@mui/material';
import { CHART_COLORS, groupedBarOptions } from '../../theme/charts';
import { SHARE_EDGES } from '../../theme/heat';
import { pct } from '../../utils/format';
import { scenarioLabel } from '../../utils/labels';
import Chart from '../common/Chart';
import HeatGrid from '../common/HeatGrid';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';

const percent = (value) => (value === null || value === undefined ? null : value * 100);
const asPercent = (share) => `${Math.round(share * 100)}%`;

/** Every regime of the run side by side: the result on paper, with realistic fills, and for buy-and-hold. */
function RegimesOverview({ results, names }) {
  const regimes = names.map((name) => results.regimes[name]);
  const labels = regimes.map((r) => r.regime.label);
  const scenarios = regimes[0].baseline.execution || [];
  return (
    <SectionCard
      title="All regimes at a glance"
      subtitle="Mean out-of-sample return of the small caps over each regime's test week."
    >
      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="On paper, with realistic fills, and just holding" />
          <Chart options={groupedBarOptions({
            categories: labels,
            series: [
              { name: 'Lag strategy, paper fills', color: CHART_COLORS.accent, values: regimes.map((r) => percent(r.baseline.mean_oos_return)) },
              { name: 'Lag strategy, realistic fills', color: CHART_COLORS.alternate, values: regimes.map((r) => percent(r.assessment?.realistic_return)) },
              { name: 'Buy-and-hold', color: CHART_COLORS.context, values: regimes.map((r) => percent(r.baseline.mean_bh_return)) },
            ],
          })} />
        </Grid>
        {scenarios.length > 0 && (
          <Grid item xs={12} lg={6}>
            <SectionTitle title="Where the edge disappears"
              note="The same strategy as the fills get more realistic from left to right, thresholds re-optimised for each." />
            <HeatGrid
              corner="regime \ fills"
              columns={scenarios.map((s) => scenarioLabel(s.spec))}
              rows={regimes.map((r) => ({
                key: r.regime.name,
                label: r.regime.label,
                values: scenarios.map((s) => r.baseline.execution.find((e) => e.name === s.name)?.reoptimized.mean_return ?? null),
              }))}
              format={(value) => pct(value, 0)}
              edges={SHARE_EDGES}
              legend={{ format: asPercent, suffix: 'of the largest value' }}
            />
          </Grid>
        )}
      </Grid>
    </SectionCard>
  );
}

export default RegimesOverview;
