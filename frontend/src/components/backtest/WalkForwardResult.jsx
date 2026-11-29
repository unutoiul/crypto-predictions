import { Box, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, coinColors, lineOptions } from '../../theme/charts';
import { intFmt, num, pct, thr } from '../../utils/format';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import { Delta, StatTile, Swatch } from '../common/values';
import { SectionTitle, Verdict } from './resultParts';

const left = (label) => ({ label, align: 'left' });

/** Results of a walk-forward run: the test periods stitched together. */
function WalkForwardResult({ wf }) {
  const order = Object.keys(wf.coins);
  const colors = coinColors(order);
  const equity = wf.equity;
  const hasRealistic = wf.mean_realistic_return !== null && wf.mean_realistic_return !== undefined;

  const tiles = [
    { label: 'Lag strategy, paper fills', value: pct(wf.mean_oos_return), note: 'stitched, mean of the small caps' },
    { label: 'Lag strategy, realistic fills', value: pct(wf.mean_realistic_return), note: wf.realistic_scenario || 'not tested' },
    { label: 'Buy-and-hold', value: pct(wf.mean_bh_return), note: 'same coins, same weeks' },
    {
      label: 'Profitable folds',
      value: `${wf.positive_folds} of ${wf.folds.length}`,
      note: hasRealistic ? `${wf.positive_folds_realistic} of ${wf.folds.length} with realistic fills` : 'test periods above zero',
    },
    { label: 'Deflated Sharpe Ratio', value: num(wf.dsr.dsr), note: `${wf.dsr.n_trials} configurations` },
    { label: 'Backtest overfitting (PBO)', value: pct(wf.pbo.pbo, 0, false) },
  ];

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {wf.start} → {wf.end}: train {wf.train_days} days, test {wf.test_days} days, step {wf.step_days} days.
        The out-of-sample weeks are stitched together.
      </Typography>
      <Verdict assessment={wf.assessment} />
      <Grid container spacing={1.5}>
        {tiles.map((tile) => (
          <Grid item xs={6} md={2} key={tile.label}><StatTile {...tile} /></Grid>
        ))}
      </Grid>

      <Grid container spacing={2}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Small-cap portfolio" note="Cumulative return over the stitched test periods." />
          <Chart options={lineOptions({
            ts: equity.ts,
            series: [
              { name: 'Lag strategy, paper fills', values: equity.portfolio.lag, color: CHART_COLORS.accent },
              { name: 'Lag strategy, realistic fills', values: equity.portfolio.realistic, color: CHART_COLORS.alternate },
              { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CHART_COLORS.context },
            ],
          })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Lag strategy by coin" note="Paper fill assumption." />
          <Chart options={lineOptions({
            ts: equity.ts,
            series: order.map((s) => ({ name: s, values: equity.series[s].lag, color: colors[s] })),
          })} />
        </Grid>
      </Grid>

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

      <SectionTitle title="Per coin, stitched out-of-sample" />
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
    </Box>
  );
}

export default WalkForwardResult;
