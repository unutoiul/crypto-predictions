import { Box, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, barOptions, coinColors, lineOptions } from '../../theme/charts';
import { intFmt, num, pct, thr } from '../../utils/format';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import { Delta, StatTile, Swatch } from '../common/values';
import ThresholdGrid from './ThresholdGrid';
import { SectionTitle, Verdict } from './resultParts';

const left = (label) => ({ label, align: 'left' });
const paperPct = (value) => (value !== undefined ? `${value > 0 ? '+' : ''}${value}%` : '–');
const sum = (values) => values.reduce((a, b) => a + b, 0);

function EquityCharts({ equity, order, colors, leader }) {
  if (!equity) return null;
  const portfolio = [
    { name: 'Lag strategy', values: equity.portfolio.lag, color: CHART_COLORS.accent },
    { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CHART_COLORS.context },
  ];
  if (equity.leader_bh) {
    portfolio.push({ name: `${leader} buy-and-hold`, values: equity.leader_bh, color: CHART_COLORS.contextLight });
  }
  const perCoin = order
    .filter((s) => equity.series[s])
    .map((s) => ({ name: s, values: equity.series[s].lag, color: colors[s] }));
  return (
    <Grid container spacing={2}>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Small-cap portfolio, out-of-sample" note="Cumulative return, equal weight, paper fill assumption." />
        <Chart options={lineOptions({ ts: equity.ts, series: portfolio })} />
      </Grid>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Lag strategy by coin, out-of-sample" note="Cumulative return per coin; the table below has the values." />
        <Chart options={lineOptions({ ts: equity.ts, series: perCoin })} />
      </Grid>
    </Grid>
  );
}

function CoinTable({ coins, order, colors, paperReturns }) {
  return (
    <DataTable
      columns={[
        'Coin', 'Buy-and-hold', 'Lag strategy', paperReturns && 'Paper B&H', paperReturns && 'Paper lag', 'Trades',
        'Win rate', 'Bars held', 'Sharpe (ann.)', 'Max drawdown', 'Entry AUC', 'No-trade minutes',
      ]}
    >
      {order.map((symbol) => {
        const coin = coins[symbol];
        const ref = (paperReturns || {})[symbol] || {};
        return (
          <TableRow key={symbol} hover>
            <TableCell>
              <Swatch color={colors[symbol]} />
              {symbol}
              {coin.group === 'reference' && (
                <Typography component="span" variant="caption" color="text.secondary"> reference</Typography>
              )}
            </TableCell>
            <TableCell align="right"><Delta value={coin.bh.total_return} /></TableCell>
            <TableCell align="right"><Delta value={coin.lag.total_return} /></TableCell>
            {paperReturns && <TableCell align="right">{paperPct(ref.bh)}</TableCell>}
            {paperReturns && <TableCell align="right">{paperPct(ref.lag)}</TableCell>}
            <TableCell align="right">{intFmt(coin.lag.n_trades)}</TableCell>
            <TableCell align="right">{pct(coin.lag.hit_rate, 0, false)}</TableCell>
            <TableCell align="right">{num(coin.lag.avg_duration_bars, 1)}</TableCell>
            <TableCell align="right">{num(coin.lag.sharpe, 1)}</TableCell>
            <TableCell align="right">{pct(coin.lag.max_drawdown, 1, false)}</TableCell>
            <TableCell align="right">{num(coin.model.entry.auc, 3)}</TableCell>
            <TableCell align="right">{num(coin.oos_zero_trade_pct, 0)}%</TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

function ExecutionSection({ scenarios }) {
  return (
    <>
      <SectionTitle title="Execution: what survives realistic fills?"
        note="Out-of-sample mean return of the small caps, thresholds re-optimised in-sample for each scenario." />
      <Chart options={barOptions({ rows: scenarios.map((s) => ({ label: s.name, value: s.reoptimized.mean_return })) })} />
      <DataTable
        columns={['Scenario', left('Fill'), 'Half-spread (bps, mean)', 'Same thresholds', 'Re-optimised thresholds',
          'Re-optimised return', 'Trades (all coins)']}
      >
        {scenarios.map((s) => {
          const spreads = Object.values(s.half_spread_bps || {});
          return (
            <TableRow key={s.name} hover>
              <TableCell>{s.name}</TableCell>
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
    </>
  );
}

function ExitsSection({ exits }) {
  return (
    <>
      <SectionTitle title="Exit rules" note="Same entry model; only the way the position is closed changes." />
      <DataTable
        columns={['Exit rule', 'Paper fills', 'Realistic fills', 'Trades per coin', 'Win rate', 'Bars held', 'Max drawdown']}
      >
        {exits.map((e) => (
          <TableRow key={e.name} hover>
            <TableCell>{e.name}</TableCell>
            <TableCell align="right"><Delta value={e.paper.mean_return} /></TableCell>
            <TableCell align="right"><Delta value={e.realistic?.mean_return} /></TableCell>
            <TableCell align="right">{num(e.paper.mean_trades, 0)}</TableCell>
            <TableCell align="right">{pct(e.paper.hit_rate, 0, false)}</TableCell>
            <TableCell align="right">{num(e.paper.avg_duration_bars, 1)}</TableCell>
            <TableCell align="right">{pct(e.paper.max_drawdown, 1, false)}</TableCell>
          </TableRow>
        ))}
      </DataTable>
    </>
  );
}

function ControlsSection({ base, controls, skipped }) {
  const rows = [
    { label: 'baseline', value: base.mean_oos_return, color: CHART_COLORS.accent },
    { label: 'buy-and-hold', value: base.mean_bh_return, color: CHART_COLORS.context },
    ...controls.map(([name, c]) => ({ label: name, value: c.mean_oos_return, color: CHART_COLORS.context })),
  ];
  return (
    <>
      <SectionTitle title="Controls"
        note="The whole procedure repeated with the signal removed or replaced. Out-of-sample mean return of the small caps, paper fills." />
      <Chart options={barOptions({ rows })} />
      <DataTable columns={['Control', left('Features'), 'Thresholds', 'In-sample', 'Out-of-sample']}>
        {controls.map(([name, c]) => (
          <TableRow key={name} hover>
            <TableCell>{name}</TableCell>
            <TableCell>{(c.features || []).join(', ')}</TableCell>
            <TableCell align="right">{thr(c.best.entry)} / {thr(c.best.hold)}</TableCell>
            <TableCell align="right"><Delta value={c.mean_is_return} /></TableCell>
            <TableCell align="right"><Delta value={c.mean_oos_return} /></TableCell>
          </TableRow>
        ))}
      </DataTable>
      {skipped.map(([name, c]) => (
        <Typography key={name} variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
          {name} skipped: {c.skipped}
        </Typography>
      ))}
    </>
  );
}

/** Results of one market regime. */
function RegimeResult({ result, config }) {
  const base = result.baseline;
  const assessment = result.assessment;
  const coins = base.coins || {};
  const order = Object.keys(coins);
  const colors = coinColors(order);
  const paper = result.paper || {};
  const paperReturns = paper.returns_pct;
  const controls = Object.entries(result.controls || {}).filter(([, c]) => !c.skipped);
  const skipped = Object.entries(result.controls || {}).filter(([, c]) => c.skipped);

  const tiles = [
    { label: 'Lag strategy, paper fills', value: pct(base.mean_oos_return), note: 'mean of the small caps' },
    { label: 'Buy-and-hold', value: pct(base.mean_bh_return), note: 'same coins, same week' },
    { label: 'Lag strategy, realistic fills', value: pct(assessment?.realistic_return), note: assessment?.realistic_scenario || 'not tested' },
    {
      label: 'Thresholds (entry / hold)',
      value: `${thr(base.best.entry)} / ${thr(base.best.hold)}`,
      note: paper.thresholds ? `paper: ${thr(paper.thresholds[0])} / ${thr(paper.thresholds[1])}` : 'paper: not reported',
    },
    { label: 'Deflated Sharpe Ratio', value: num(base.dsr.dsr), note: `${base.dsr.n_trials} configurations tried` },
    { label: 'Backtest overfitting (PBO)', value: pct(base.pbo.pbo, 0, false), note: `${base.pbo.n_splits} train / test splits` },
  ];

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {result.regime.start} → {result.regime.end} (UTC). Trained on {intFmt(result.split.in_sample.bars)} bars up to{' '}
        {result.split.in_sample.end}; tested on {intFmt(result.split.out_of_sample.bars)} bars from{' '}
        {result.split.out_of_sample.start}.
      </Typography>
      <Verdict assessment={assessment} />

      <Grid container spacing={1.5}>
        {tiles.map((tile) => (
          <Grid item xs={6} md={2} key={tile.label}><StatTile {...tile} /></Grid>
        ))}
      </Grid>

      <EquityCharts equity={base.equity} order={order} colors={colors} leader={config.leader} />

      <SectionTitle title="Per coin, out-of-sample"
        note={paperReturns ? '“Paper” columns are the values published for this regime (truncated to whole percent).' : undefined} />
      <CoinTable coins={coins} order={order} colors={colors} paperReturns={paperReturns} />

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
      </Grid>

      {base.execution?.length > 0 && <ExecutionSection scenarios={base.execution} />}
      {base.exits?.length > 0 && <ExitsSection exits={base.exits} />}
      {controls.length > 0 && <ControlsSection base={base} controls={controls} skipped={skipped} />}
    </Box>
  );
}

export default RegimeResult;
