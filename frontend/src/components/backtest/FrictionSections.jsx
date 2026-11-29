/** What changes the headline result: how orders fill, how positions are closed, and what the models are fed. */
import { Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, barOptions, groupedBarOptions } from '../../theme/charts';
import { SHARE_EDGES } from '../../theme/heat';
import { intFmt, num, pct, thr } from '../../utils/format';
import { controlLabel, exitLabel, featureLabel, scenarioLabel } from '../../utils/labels';
import { sum } from '../../utils/runStats';
import { explain } from '../../utils/termHelp';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import HeatGrid from '../common/HeatGrid';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta } from '../common/values';

const left = (label) => ({ label, align: 'left' });
const percent = (value) => (value === null || value === undefined ? null : value * 100);
const asPercent = (share) => `${Math.round(share * 100)}%`;

/** The config name of an entry, shown under its plain-language label (reports and CSV files use it). */
function Named({ label, name }) {
  return (
    <>
      {label}
      <Typography variant="caption" color="text.secondary" component="div">{name}</Typography>
    </>
  );
}

export function ExecutionSection({ base, order }) {
  const scenarios = base.execution;
  return (
    <SectionCard
      title="Execution: what survives realistic fills?"
      subtitle="The paper buys and sells at the closing price of the minute that produced the signal. Nobody can: the signal exists only once that price has printed. Each step below removes one such assumption."
    >
      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Mean return of the small caps, test week" note="Thresholds re-optimised on the training period for each scenario." />
          <Chart options={barOptions({ rows: scenarios.map((s) => ({ label: scenarioLabel(s.spec), value: s.reoptimized.mean_return })) })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="The same, coin by coin" />
          <HeatGrid
            corner="fills \ coin"
            columns={order}
            rows={scenarios.map((s) => ({ key: s.name, label: scenarioLabel(s.spec), values: order.map((symbol) => s.reoptimized.returns[symbol] ?? null) }))}
            format={(value) => pct(value, 0)}
            edges={SHARE_EDGES}
            legend={{ format: asPercent, suffix: 'of the largest value' }}
          />
        </Grid>
      </Grid>
      <SectionTitle title="Scenarios" />
      <DataTable
        columns={['Scenario', left('Fill'), 'Half-spread (bps, mean)', 'Same thresholds', 'Re-optimised thresholds',
          'Re-optimised return', 'Trades (all coins)']}
      >
        {scenarios.map((s) => {
          const spreads = Object.values(s.half_spread_bps || {});
          return (
            <TableRow key={s.name} hover>
              <TableCell><Named label={scenarioLabel(s.spec)} name={s.name} /></TableCell>
              <TableCell>{s.spec.fill === 'next_open' ? 'next bar open' : 'signal bar close'}</TableCell>
              <TableCell align="right">{spreads.length ? num(sum(spreads) / spreads.length, 1) : '–'}</TableCell>
              <TableCell align="right"><Delta value={s.same_thresholds.mean_return} /></TableCell>
              <TableCell align="right">{thr(s.reoptimized.entry)} / {thr(s.reoptimized.hold)}</TableCell>
              <TableCell align="right"><Delta value={s.reoptimized.mean_return} /></TableCell>
              <TableCell align="right">{intFmt(sum(Object.values(s.reoptimized.trades || {})))}</TableCell>
            </TableRow>
          );
        })}
      </DataTable>
      {base.realistic_scenario && (
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
          “Realistic fills” elsewhere on this page means the {base.realistic_scenario} scenario.
          {scenarios.some((s) => s.spec.notional_usdt) && ' A scenario with an order-size cap places far fewer trades (last column), which is why it also loses less.'}
        </Typography>
      )}
    </SectionCard>
  );
}

export function ExitsSection({ exits }) {
  const hasRealistic = exits.some((e) => e.realistic);
  const series = [
    { name: 'Paper fills', color: CHART_COLORS.accent, values: exits.map((e) => percent(e.paper.mean_return)) },
    hasRealistic && { name: 'Realistic fills', color: CHART_COLORS.alternate, values: exits.map((e) => percent(e.realistic?.mean_return)) },
  ].filter(Boolean);
  return (
    <SectionCard
      title="Exit rules"
      subtitle="Same entry model; only the way the position is closed changes. Is the hold model worth its complexity, and does any other exit rescue the strategy under realistic fills?"
    >
      <SectionTitle title="Mean return of the small caps, test week" />
      <Chart options={groupedBarOptions({ categories: exits.map((e) => exitLabel(e.spec)), series })} />
      <SectionTitle title="Per exit rule" />
      <DataTable
        columns={[
          'Exit rule', 'Paper fills', 'Realistic fills', 'Trades per coin',
          { label: 'Win rate', align: 'right', help: explain('The share of trades that made money, averaged across the coins.',
            'If one coin won 40% of its trades and another won 60%, this shows 50%.') },
          { label: 'Bars held', align: 'right', help: explain('How many minutes a trade stayed open on average. Each coin gets equal weight.',
            'If trades averaged 2 minutes for one coin and 4 for another, this shows 3 bars.') },
          { label: 'Max drawdown', align: 'right', help: explain('Finds each coin’s biggest drop from a previous high, then averages those drops.',
            'If the worst drops were 10% and 20%, this shows 15%.') },
        ]}
      >
        {exits.map((e) => (
          <TableRow key={e.name} hover>
            <TableCell><Named label={exitLabel(e.spec)} name={e.name} /></TableCell>
            <TableCell align="right"><Delta value={e.paper.mean_return} /></TableCell>
            <TableCell align="right"><Delta value={e.realistic?.mean_return} /></TableCell>
            <TableCell align="right">{num(e.paper.mean_trades, 0)}</TableCell>
            <TableCell align="right">{pct(e.paper.hit_rate, 0, false)}</TableCell>
            <TableCell align="right">{num(e.paper.avg_duration_bars, 1)}</TableCell>
            <TableCell align="right">{pct(e.paper.max_drawdown, 1, false)}</TableCell>
          </TableRow>
        ))}
      </DataTable>
    </SectionCard>
  );
}

export function ControlsSection({ base, controls, skipped, leader }) {
  const rows = [
    { label: controlLabel('baseline', leader), value: base.mean_oos_return, color: CHART_COLORS.accent },
    { label: 'Buy-and-hold', value: base.mean_bh_return, color: CHART_COLORS.context },
    ...controls.map(([name, c]) => ({ label: controlLabel(name, leader), value: c.mean_oos_return, color: CHART_COLORS.context })),
  ];
  return (
    <SectionCard
      title="Controls"
      subtitle={`The whole procedure repeated with the signal removed or replaced. If the result needs ${leader}'s lead, it should vanish when ${leader}'s returns are shifted in time, and it should not appear with random labels.`}
    >
      <SectionTitle title="Mean return of the small caps, test week" note="Paper fills." />
      <Chart options={barOptions({ rows })} />
      <SectionTitle title="Per control" />
      <DataTable columns={['Control', left('Features'), 'Thresholds', 'In-sample', 'Out-of-sample', 'Deflated Sharpe Ratio']}>
        {controls.map(([name, c]) => (
          <TableRow key={name} hover>
            <TableCell><Named label={controlLabel(name, leader)} name={name} /></TableCell>
            <TableCell>{(c.features || []).map((feature) => featureLabel(feature, c.leader || leader)).join(', ')}</TableCell>
            <TableCell align="right">{thr(c.best.entry)} / {thr(c.best.hold)}</TableCell>
            <TableCell align="right"><Delta value={c.mean_is_return} /></TableCell>
            <TableCell align="right"><Delta value={c.mean_oos_return} /></TableCell>
            <TableCell align="right">{num(c.dsr?.dsr)}</TableCell>
          </TableRow>
        ))}
      </DataTable>
      {skipped.map(([name, c]) => (
        <Typography key={name} variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
          {controlLabel(name, leader)} skipped: {c.skipped}
        </Typography>
      ))}
    </SectionCard>
  );
}
