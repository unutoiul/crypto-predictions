import { Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, coinColors, groupedBarOptions, lineOptions } from '../../theme/charts';
import { intFmt, num, pct, thr } from '../../utils/format';
import { scenarioLabel } from '../../utils/labels';
import { realisticScenario } from '../../utils/runStats';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta, Swatch } from '../common/values';
import { ControlsSection, ExecutionSection, ExitsSection } from './FrictionSections';
import ThresholdSection from './ThresholdSection';
import { TileRow, Verdict } from './resultParts';

const paperPct = (value) => (value !== undefined ? `${value > 0 ? '+' : ''}${value}%` : '–');
const percent = (value) => (value === null || value === undefined ? null : value * 100);

function EquityCharts({ equity, order, colors, leader }) {
  if (!equity) return null;
  const hasRealistic = Boolean(equity.portfolio.realistic);
  const portfolio = [
    { name: 'Lag strategy, paper fills', values: equity.portfolio.lag, color: CHART_COLORS.accent },
    { name: 'Lag strategy, realistic fills', values: equity.portfolio.realistic, color: CHART_COLORS.alternate },
    { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CHART_COLORS.context },
    { name: `${leader} buy-and-hold`, values: equity.leader_bh, color: CHART_COLORS.contextLight },
  ];
  const perCoin = (key) => order
    .filter((s) => equity.series[s])
    .map((s) => ({ name: s, values: equity.series[s][key], color: colors[s] }));
  return (
    <>
      <SectionTitle title="Small-cap portfolio over the test week"
        note={`Cumulative return of equal stakes in the small caps${hasRealistic ? '. The gap between the blue and orange lines is what the fill assumption is worth' : ', paper fill assumption'}.`} />
      <Chart options={lineOptions({ ts: equity.ts, series: portfolio, height: 320 })} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Lag strategy by coin, paper fills" note="Cumulative return per coin." />
          <Chart options={lineOptions({ ts: equity.ts, series: perCoin('lag') })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          {hasRealistic ? (
            <>
              <SectionTitle title="Lag strategy by coin, realistic fills" note="The same coins, filled at the next bar and paying the spread." />
              <Chart options={lineOptions({ ts: equity.ts, series: perCoin('realistic') })} />
            </>
          ) : (
            <>
              <SectionTitle title="Buy-and-hold by coin" note="What simply holding each coin returned." />
              <Chart options={lineOptions({ ts: equity.ts, series: perCoin('bh') })} />
            </>
          )}
        </Grid>
      </Grid>
    </>
  );
}

function CoinCharts({ coins, order, realistic }) {
  const series = [
    { name: 'Lag strategy, paper fills', color: CHART_COLORS.accent, values: order.map((s) => percent(coins[s].lag.total_return)) },
    realistic && { name: 'Lag strategy, realistic fills', color: CHART_COLORS.alternate, values: order.map((s) => percent(realistic.reoptimized.returns[s])) },
    { name: 'Buy-and-hold', color: CHART_COLORS.context, values: order.map((s) => percent(coins[s].bh.total_return)) },
  ].filter(Boolean);
  const perTrade = [
    { name: 'Average profit per trade, paper fills', color: CHART_COLORS.accent,
      values: order.map((s) => (coins[s].lag.avg_trade_return === null ? null : coins[s].lag.avg_trade_return * 1e4)) },
    { name: 'Spread cost of a round trip', color: CHART_COLORS.context, values: order.map((s) => 2 * coins[s].roll_half_spread_bps) },
  ];
  return (
    <Grid container spacing={3}>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Return over the test week" note="Each coin under the paper's fills, under realistic fills, and when simply held." />
        <Chart options={groupedBarOptions({ categories: order, series })} />
      </Grid>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="What a trade earns on paper, and what the spread would take"
          note="Basis points per trade. The paper profit is after fees but assumes a fill at the price that produced the signal; buying and selling at the real bid and ask costs the grey bar on top. A spread of 0 means it could not be estimated." />
        <Chart options={groupedBarOptions({ categories: order, series: perTrade, format: VALUE_FORMATS.bps, axisSuffix: '' })} />
      </Grid>
    </Grid>
  );
}

function CoinTable({ coins, order, colors, paperReturns, realistic }) {
  return (
    <DataTable
      columns={[
        'Coin', 'Buy-and-hold', 'Lag strategy', realistic && 'Lag, realistic fills', paperReturns && 'Paper B&H',
        paperReturns && 'Paper lag', 'Trades', 'Win rate', 'Per trade (bps)', 'Bars held', 'Time in market',
        'Sharpe (ann.)', 'Max drawdown', 'Half-spread (bps)', 'No-trade minutes',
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
            {realistic && <TableCell align="right"><Delta value={realistic.reoptimized.returns[symbol]} /></TableCell>}
            {paperReturns && <TableCell align="right">{paperPct(ref.bh)}</TableCell>}
            {paperReturns && <TableCell align="right">{paperPct(ref.lag)}</TableCell>}
            <TableCell align="right">{intFmt(coin.lag.n_trades)}</TableCell>
            <TableCell align="right">{pct(coin.lag.hit_rate, 0, false)}</TableCell>
            <TableCell align="right">{num(coin.lag.avg_trade_return === null ? null : coin.lag.avg_trade_return * 1e4, 1)}</TableCell>
            <TableCell align="right">{num(coin.lag.avg_duration_bars, 1)}</TableCell>
            <TableCell align="right">{pct(coin.lag.exposure, 0, false)}</TableCell>
            <TableCell align="right">{num(coin.lag.sharpe, 1)}</TableCell>
            <TableCell align="right">{pct(coin.lag.max_drawdown, 1, false)}</TableCell>
            <TableCell align="right">{num(coin.roll_half_spread_bps, 1)}</TableCell>
            <TableCell align="right">{num(coin.oos_zero_trade_pct, 0)}%</TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

/** Backtest of one market regime: the frozen models traded over the week they were not trained on. */
function RegimeResult({ result, config }) {
  const base = result.baseline;
  const assessment = result.assessment;
  const coins = base.coins || {};
  const order = Object.keys(coins);
  const colors = coinColors(order);
  const paper = result.paper || {};
  const paperReturns = paper.returns_pct;
  const realistic = realisticScenario(base);
  const controls = Object.entries(result.controls || {}).filter(([, c]) => !c.skipped);
  const skipped = Object.entries(result.controls || {}).filter(([, c]) => c.skipped);

  const tiles = [
    { label: 'Lag strategy, paper fills', value: pct(base.mean_oos_return), note: 'mean of the small caps' },
    { label: 'Lag strategy, realistic fills', value: pct(assessment?.realistic_return), note: realistic ? scenarioLabel(realistic.spec) : 'not tested' },
    { label: 'Buy-and-hold', value: pct(base.mean_bh_return), note: 'same coins, same week' },
    {
      label: 'Thresholds (entry / hold)',
      value: `${thr(base.best.entry)} / ${thr(base.best.hold)}`,
      note: paper.thresholds ? `paper: ${thr(paper.thresholds[0])} / ${thr(paper.thresholds[1])}` : 'paper: not reported',
    },
    { label: 'Deflated Sharpe Ratio', value: num(base.dsr.dsr), note: `${base.dsr.n_trials} configurations tried` },
    { label: 'Backtest overfitting (PBO)', value: pct(base.pbo.pbo, 0, false), note: `${base.pbo.n_splits} train / test splits` },
  ];

  return (
    <>
      <SectionCard
        title={result.regime.label}
        subtitle={`${result.regime.start} → ${result.regime.end} (UTC). Trained on ${intFmt(result.split.in_sample.bars)} bars up to ${result.split.in_sample.end}; tested on ${intFmt(result.split.out_of_sample.bars)} bars from ${result.split.out_of_sample.start}.`}
      >
        <Verdict assessment={assessment} />
        <TileRow tiles={tiles} />
        <EquityCharts equity={base.equity} order={order} colors={colors} leader={config.leader} />
      </SectionCard>

      <SectionCard title="Coin by coin"
        subtitle={paperReturns ? '“Paper” columns in the table are the values published for this regime (truncated to whole percent).' : undefined}>
        <CoinCharts coins={coins} order={order} realistic={realistic} />
        <SectionTitle title="Per coin, out-of-sample" />
        <CoinTable coins={coins} order={order} colors={colors} paperReturns={paperReturns} realistic={realistic} />
      </SectionCard>

      <ThresholdSection base={base} />
      {base.execution?.length > 0 && <ExecutionSection base={base} order={order} />}
      {base.exits?.length > 0 && <ExitsSection exits={base.exits} />}
      {controls.length > 0 && <ControlsSection base={base} controls={controls} skipped={skipped} leader={config.leader} />}
    </>
  );
}

export default RegimeResult;
