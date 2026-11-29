import { Grid, TableCell, TableRow } from '@mui/material';
import { CHART_COLORS, coinColors, groupedBarOptions, lineOptions } from '../../theme/charts';
import { intFmt, num, pct, thr } from '../../utils/format';
import { scenarioLabel } from '../../utils/labels';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta, Swatch } from '../common/values';
import { TileRow, Verdict } from './resultParts';

const left = (label) => ({ label, align: 'left' });
const percent = (value) => (value === null || value === undefined ? null : value * 100);

/** Results of a walk-forward run: the test periods stitched together. */
function WalkForwardResult({ wf, config }) {
  const order = Object.keys(wf.coins);
  const colors = coinColors(order);
  const equity = wf.equity;
  const hasRealistic = wf.mean_realistic_return !== null && wf.mean_realistic_return !== undefined;
  const realisticSpec = (config?.execution_scenarios || []).find((s) => s.name === wf.realistic_scenario);

  const tiles = [
    { label: 'Lag strategy, paper fills', value: pct(wf.mean_oos_return), note: 'stitched, mean of the small caps' },
    { label: 'Lag strategy, realistic fills', value: pct(wf.mean_realistic_return), note: realisticSpec ? scenarioLabel(realisticSpec) : (wf.realistic_scenario || 'not tested') },
    { label: 'Buy-and-hold', value: pct(wf.mean_bh_return), note: 'same coins, same weeks' },
    {
      label: 'Profitable folds',
      value: `${wf.positive_folds} of ${wf.folds.length}`,
      note: hasRealistic ? `${wf.positive_folds_realistic} of ${wf.folds.length} with realistic fills` : 'test periods above zero',
    },
    { label: 'Deflated Sharpe Ratio', value: num(wf.dsr.dsr), note: `${wf.dsr.n_trials} configurations` },
    { label: 'Backtest overfitting (PBO)', value: pct(wf.pbo.pbo, 0, false) },
  ];
  const foldSeries = [
    { name: 'Lag strategy, paper fills', color: CHART_COLORS.accent, values: wf.folds.map((f) => percent(f.mean_oos_return)) },
    hasRealistic && { name: 'Lag strategy, realistic fills', color: CHART_COLORS.alternate, values: wf.folds.map((f) => percent(f.mean_realistic_return)) },
    { name: 'Buy-and-hold', color: CHART_COLORS.context, values: wf.folds.map((f) => percent(f.mean_bh_return)) },
  ].filter(Boolean);

  return (
    <>
      <SectionCard
        title={`Walk-forward ${wf.start} → ${wf.end}`}
        subtitle={`Train ${wf.train_days} days, test the next ${wf.test_days}, move on by ${wf.step_days} and repeat. The test periods are stitched into one track, so no result comes from a single lucky week.`}
      >
        <Verdict assessment={wf.assessment} />
        <TileRow tiles={tiles} />
        <Grid container spacing={3}>
          <Grid item xs={12} lg={6}>
            <SectionTitle title="Small-cap portfolio, value of 1 invested"
              note="Stitched test periods on a logarithmic scale: each gridline is ten times the one below, so a track that multiplies and one that is wiped out both stay readable." />
            <Chart options={lineOptions({
              ts: equity.ts,
              growth: true,
              series: [
                { name: 'Lag strategy, paper fills', values: equity.portfolio.lag, color: CHART_COLORS.accent },
                { name: 'Lag strategy, realistic fills', values: equity.portfolio.realistic, color: CHART_COLORS.alternate },
                { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CHART_COLORS.context },
              ],
            })} />
          </Grid>
          <Grid item xs={12} lg={6}>
            <SectionTitle title="Lag strategy by coin, value of 1 invested" note="Paper fill assumption, same logarithmic scale." />
            <Chart options={lineOptions({
              ts: equity.ts,
              growth: true,
              series: order.map((s) => ({ name: s, values: equity.series[s].lag, color: colors[s] })),
            })} />
          </Grid>
        </Grid>
      </SectionCard>

      <SectionCard title="Fold by fold" subtitle="Mean return of the small caps in each test period. A strategy that works shows the same picture in every fold.">
        <Chart options={groupedBarOptions({ categories: wf.folds.map((f) => f.oos_start), series: foldSeries, vertical: true, height: 300 })} />
        <SectionTitle title="Folds" />
        <DataTable
          columns={['Fold', left('Test from'), left('Test to'), 'Thresholds', 'In-sample', 'Paper fills', 'Realistic fills',
            'Buy-and-hold', 'Out-of-sample rank']}
        >
          {wf.folds.map((fold) => (
            <TableRow key={fold.index} hover>
              <TableCell>{fold.index}</TableCell>
              <TableCell>{fold.oos_start}</TableCell>
              <TableCell>{fold.oos_end}</TableCell>
              <TableCell align="right">{thr(fold.best.entry)} / {thr(fold.best.hold)}</TableCell>
              <TableCell align="right"><Delta value={fold.mean_is_return} /></TableCell>
              <TableCell align="right"><Delta value={fold.mean_oos_return} /></TableCell>
              <TableCell align="right"><Delta value={fold.mean_realistic_return} /></TableCell>
              <TableCell align="right"><Delta value={fold.mean_bh_return} /></TableCell>
              <TableCell align="right">{fold.oos_rank_of_selected}</TableCell>
            </TableRow>
          ))}
        </DataTable>
      </SectionCard>

      <SectionCard title="Coin by coin" subtitle="Stitched out-of-sample results.">
        <DataTable
          columns={['Coin', 'Buy-and-hold', 'Lag, paper fills', 'Lag, realistic fills', 'Trades', 'Win rate',
            'Sharpe (ann.)', 'Max drawdown']}
        >
          {order.map((symbol) => {
            const coin = wf.coins[symbol];
            return (
              <TableRow key={symbol} hover>
                <TableCell><Swatch color={colors[symbol]} />{symbol}</TableCell>
                <TableCell align="right"><Delta value={coin.bh.total_return} /></TableCell>
                <TableCell align="right"><Delta value={coin.lag.total_return} /></TableCell>
                <TableCell align="right"><Delta value={coin.realistic?.total_return} /></TableCell>
                <TableCell align="right">{intFmt(coin.lag.n_trades)}</TableCell>
                <TableCell align="right">{pct(coin.lag.hit_rate, 0, false)}</TableCell>
                <TableCell align="right">{num(coin.lag.sharpe, 1)}</TableCell>
                <TableCell align="right">{pct(coin.lag.max_drawdown, 1, false)}</TableCell>
              </TableRow>
            );
          })}
        </DataTable>
      </SectionCard>
    </>
  );
}

export default WalkForwardResult;
