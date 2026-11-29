import { useState } from 'react';
import {
  Alert,
  Box,
  Chip,
  Grid,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  Typography,
} from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { Delta, StatTile, Swatch, ThresholdGrid } from './research/widgets';
import {
  ACCENT,
  CONTEXT,
  CONTEXT_LIGHT,
  SERIES,
  STATUS,
  barOptions,
  coinColors,
  intFmt,
  lineOptions,
  num,
  pct,
  thr,
} from './research/format';

const head = (label, align = 'right') => (
  <TableCell align={align} key={label}>
    <strong>{label}</strong>
  </TableCell>
);

function SectionTitle({ title, note }) {
  return (
    <Box sx={{ mt: 3, mb: 1 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 600, color: 'text.primary' }}>{title}</Typography>
      {note && <Typography variant="body2" color="text.secondary">{note}</Typography>}
    </Box>
  );
}

function Verdict({ assessment }) {
  if (!assessment) return null;
  const status = STATUS[assessment.status] || { severity: 'info' };
  return (
    <Alert severity={status.severity} sx={{ mb: 2 }}>
      <Typography variant="subtitle2" sx={{ color: 'inherit' }}>{assessment.headline}</Typography>
      <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5 }}>
        {assessment.points.map((point, index) => (
          <Typography component="li" variant="body2" key={index} sx={{ color: 'inherit' }}>
            {point.text}
          </Typography>
        ))}
      </Box>
    </Alert>
  );
}

function EquityCharts({ equity, order, colors, leader }) {
  if (!equity) return null;
  const portfolio = [
    { name: 'Lag strategy', values: equity.portfolio.lag, color: ACCENT },
    { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CONTEXT },
  ];
  if (equity.leader_bh) portfolio.push({ name: `${leader} buy-and-hold`, values: equity.leader_bh, color: CONTEXT_LIGHT });
  const perCoin = order
    .filter((s) => equity.series[s])
    .map((s) => ({ name: s, values: equity.series[s].lag, color: colors[s] }));
  return (
    <Grid container spacing={2}>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Small-cap portfolio, out-of-sample" note="Cumulative return, equal weight, paper fill assumption." />
        <HighchartsReact highcharts={Highcharts} options={lineOptions({ ts: equity.ts, series: portfolio })} />
      </Grid>
      <Grid item xs={12} lg={6}>
        <SectionTitle title="Lag strategy by coin, out-of-sample" note="Cumulative return per coin; the table below has the values." />
        <HighchartsReact highcharts={Highcharts} options={lineOptions({ ts: equity.ts, series: perCoin })} />
      </Grid>
    </Grid>
  );
}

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

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {result.regime.start} → {result.regime.end} (UTC). Trained on {intFmt(result.split.in_sample.bars)} bars up to{' '}
        {result.split.in_sample.end}; tested on {intFmt(result.split.out_of_sample.bars)} bars from{' '}
        {result.split.out_of_sample.start}.
      </Typography>
      <Verdict assessment={assessment} />

      <Grid container spacing={1.5}>
        <Grid item xs={6} md={2}>
          <StatTile label="Lag strategy, paper fills" value={pct(base.mean_oos_return)} note="mean of the small caps" />
        </Grid>
        <Grid item xs={6} md={2}>
          <StatTile label="Buy-and-hold" value={pct(base.mean_bh_return)} note="same coins, same week" />
        </Grid>
        <Grid item xs={6} md={2}>
          <StatTile label="Lag strategy, realistic fills" value={pct(assessment?.realistic_return)}
            note={assessment?.realistic_scenario || 'not tested'} />
        </Grid>
        <Grid item xs={6} md={2}>
          <StatTile label="Thresholds (entry / hold)" value={`${thr(base.best.entry)} / ${thr(base.best.hold)}`}
            note={paper.thresholds ? `paper: ${thr(paper.thresholds[0])} / ${thr(paper.thresholds[1])}` : 'paper: not reported'} />
        </Grid>
        <Grid item xs={6} md={2}>
          <StatTile label="Deflated Sharpe Ratio" value={num(base.dsr.dsr)} note={`${base.dsr.n_trials} configurations tried`} />
        </Grid>
        <Grid item xs={6} md={2}>
          <StatTile label="Backtest overfitting (PBO)" value={pct(base.pbo.pbo, 0, false)} note={`${base.pbo.n_splits} train / test splits`} />
        </Grid>
      </Grid>

      <EquityCharts equity={base.equity} order={order} colors={colors} leader={config.leader} />

      <SectionTitle title="Per coin, out-of-sample"
        note={paperReturns ? '“Paper” columns are the values published for this regime (truncated to whole percent).' : undefined} />
      <TableContainer>
        <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
          <TableHead>
            <TableRow>
              {head('Coin', 'left')}
              {head('Buy-and-hold')}
              {head('Lag strategy')}
              {paperReturns && head('Paper B&H')}
              {paperReturns && head('Paper lag')}
              {head('Trades')}
              {head('Win rate')}
              {head('Bars held')}
              {head('Sharpe (ann.)')}
              {head('Max drawdown')}
              {head('Entry AUC')}
              {head('No-trade minutes')}
            </TableRow>
          </TableHead>
          <TableBody>
            {order.map((symbol) => {
              const coin = coins[symbol];
              const ref = (paperReturns || {})[symbol] || {};
              return (
                <TableRow key={symbol} hover>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>
                    <Swatch color={colors[symbol]} />
                    {symbol}
                    {coin.group === 'reference' && (
                      <Typography component="span" variant="caption" color="text.secondary"> reference</Typography>
                    )}
                  </TableCell>
                  <TableCell align="right"><Delta value={coin.bh.total_return} /></TableCell>
                  <TableCell align="right"><Delta value={coin.lag.total_return} /></TableCell>
                  {paperReturns && <TableCell align="right">{ref.bh !== undefined ? `${ref.bh > 0 ? '+' : ''}${ref.bh}%` : '–'}</TableCell>}
                  {paperReturns && <TableCell align="right">{ref.lag !== undefined ? `${ref.lag > 0 ? '+' : ''}${ref.lag}%` : '–'}</TableCell>}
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
          </TableBody>
        </Table>
      </TableContainer>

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

      {base.execution && base.execution.length > 0 && (
        <>
          <SectionTitle title="Execution: what survives realistic fills?"
            note="Out-of-sample mean return of the small caps, thresholds re-optimised in-sample for each scenario." />
          <HighchartsReact highcharts={Highcharts}
            options={barOptions({ rows: base.execution.map((s) => ({ label: s.name, value: s.reoptimized.mean_return })) })} />
          <TableContainer>
            <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
              <TableHead>
                <TableRow>
                  {head('Scenario', 'left')}
                  {head('Fill', 'left')}
                  {head('Half-spread (bps, mean)')}
                  {head('Same thresholds')}
                  {head('Re-optimised thresholds')}
                  {head('Re-optimised return')}
                  {head('Trades (all coins)')}
                </TableRow>
              </TableHead>
              <TableBody>
                {base.execution.map((s) => {
                  const spreads = Object.values(s.half_spread_bps || {});
                  const trades = Object.values(s.reoptimized.trades || {}).reduce((a, b) => a + b, 0);
                  return (
                    <TableRow key={s.name} hover>
                      <TableCell>{s.name}</TableCell>
                      <TableCell>{s.spec.fill === 'next_open' ? 'next bar open' : 'signal bar close'}</TableCell>
                      <TableCell align="right">{spreads.length ? num(spreads.reduce((a, b) => a + b, 0) / spreads.length, 1) : '–'}</TableCell>
                      <TableCell align="right"><Delta value={s.same_thresholds.mean_return} /></TableCell>
                      <TableCell align="right">{thr(s.reoptimized.entry)} / {thr(s.reoptimized.hold)}</TableCell>
                      <TableCell align="right"><Delta value={s.reoptimized.mean_return} /></TableCell>
                      <TableCell align="right">{intFmt(trades)}</TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        </>
      )}

      {base.exits && base.exits.length > 0 && (
        <>
          <SectionTitle title="Exit rules" note="Same entry model; only the way the position is closed changes." />
          <TableContainer>
            <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
              <TableHead>
                <TableRow>
                  {head('Exit rule', 'left')}
                  {head('Paper fills')}
                  {head('Realistic fills')}
                  {head('Trades per coin')}
                  {head('Win rate')}
                  {head('Bars held')}
                  {head('Max drawdown')}
                </TableRow>
              </TableHead>
              <TableBody>
                {base.exits.map((e) => (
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
              </TableBody>
            </Table>
          </TableContainer>
        </>
      )}

      {controls.length > 0 && (
        <>
          <SectionTitle title="Controls"
            note="The whole procedure repeated with the signal removed or replaced. Out-of-sample mean return of the small caps, paper fills." />
          <HighchartsReact highcharts={Highcharts}
            options={barOptions({
              rows: [
                { label: 'baseline', value: base.mean_oos_return, color: ACCENT },
                { label: 'buy-and-hold', value: base.mean_bh_return, color: CONTEXT },
                ...controls.map(([name, c]) => ({ label: name, value: c.mean_oos_return, color: CONTEXT })),
              ],
            })} />
          <TableContainer>
            <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
              <TableHead>
                <TableRow>
                  {head('Control', 'left')}
                  {head('Features', 'left')}
                  {head('Thresholds')}
                  {head('In-sample')}
                  {head('Out-of-sample')}
                </TableRow>
              </TableHead>
              <TableBody>
                {controls.map(([name, c]) => (
                  <TableRow key={name} hover>
                    <TableCell>{name}</TableCell>
                    <TableCell>{(c.features || []).join(', ')}</TableCell>
                    <TableCell align="right">{thr(c.best.entry)} / {thr(c.best.hold)}</TableCell>
                    <TableCell align="right"><Delta value={c.mean_is_return} /></TableCell>
                    <TableCell align="right"><Delta value={c.mean_oos_return} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
          {skipped.map(([name, c]) => (
            <Typography key={name} variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
              {name} skipped: {c.skipped}
            </Typography>
          ))}
        </>
      )}
    </Box>
  );
}

function WalkForwardResult({ wf }) {
  const order = Object.keys(wf.coins);
  const colors = coinColors(order);
  const equity = wf.equity;
  const hasRealistic = wf.mean_realistic_return !== null && wf.mean_realistic_return !== undefined;
  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {wf.start} → {wf.end}: train {wf.train_days} days, test {wf.test_days} days, step {wf.step_days} days.
        The out-of-sample weeks are stitched together.
      </Typography>
      <Verdict assessment={wf.assessment} />
      <Grid container spacing={1.5}>
        <Grid item xs={6} md={2}><StatTile label="Lag strategy, paper fills" value={pct(wf.mean_oos_return)} note="stitched, mean of the small caps" /></Grid>
        <Grid item xs={6} md={2}><StatTile label="Lag strategy, realistic fills" value={pct(wf.mean_realistic_return)} note={wf.realistic_scenario || 'not tested'} /></Grid>
        <Grid item xs={6} md={2}><StatTile label="Buy-and-hold" value={pct(wf.mean_bh_return)} note="same coins, same weeks" /></Grid>
        <Grid item xs={6} md={2}><StatTile label="Profitable folds" value={`${wf.positive_folds} of ${wf.folds.length}`}
          note={hasRealistic ? `${wf.positive_folds_realistic} of ${wf.folds.length} with realistic fills` : 'test periods above zero'} /></Grid>
        <Grid item xs={6} md={2}><StatTile label="Deflated Sharpe Ratio" value={num(wf.dsr.dsr)} note={`${wf.dsr.n_trials} configurations`} /></Grid>
        <Grid item xs={6} md={2}><StatTile label="Backtest overfitting (PBO)" value={pct(wf.pbo.pbo, 0, false)} /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Small-cap portfolio" note="Cumulative return over the stitched test periods." />
          <HighchartsReact highcharts={Highcharts} options={lineOptions({
            ts: equity.ts,
            series: [
              { name: 'Lag strategy, paper fills', values: equity.portfolio.lag, color: ACCENT },
              { name: 'Lag strategy, realistic fills', values: equity.portfolio.realistic, color: SERIES[1] },
              { name: 'Buy-and-hold', values: equity.portfolio.bh, color: CONTEXT },
            ],
          })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Lag strategy by coin" note="Paper fill assumption." />
          <HighchartsReact highcharts={Highcharts} options={lineOptions({
            ts: equity.ts,
            series: order.map((s) => ({ name: s, values: equity.series[s].lag, color: colors[s] })),
          })} />
        </Grid>
      </Grid>
      <SectionTitle title="Folds" />
      <TableContainer>
        <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
          <TableHead>
            <TableRow>
              {head('Fold', 'left')}
              {head('Test from', 'left')}
              {head('Test to', 'left')}
              {head('Thresholds')}
              {head('In-sample')}
              {head('Paper fills')}
              {head('Realistic fills')}
              {head('Buy-and-hold')}
              {head('Out-of-sample rank')}
            </TableRow>
          </TableHead>
          <TableBody>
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
          </TableBody>
        </Table>
      </TableContainer>
      <SectionTitle title="Per coin, stitched out-of-sample" />
      <TableContainer>
        <Table size="small" sx={{ '& td': { whiteSpace: 'nowrap' } }}>
          <TableHead>
            <TableRow>
              {head('Coin', 'left')}
              {head('Buy-and-hold')}
              {head('Lag, paper fills')}
              {head('Lag, realistic fills')}
              {head('Trades')}
              {head('Win rate')}
              {head('Sharpe (ann.)')}
              {head('Max drawdown')}
            </TableRow>
          </TableHead>
          <TableBody>
            {order.map((symbol) => (
              <TableRow key={symbol} hover>
                <TableCell><Swatch color={colors[symbol]} />{symbol}</TableCell>
                <TableCell align="right"><Delta value={wf.coins[symbol].bh.total_return} /></TableCell>
                <TableCell align="right"><Delta value={wf.coins[symbol].lag.total_return} /></TableCell>
                <TableCell align="right"><Delta value={wf.coins[symbol].realistic?.total_return} /></TableCell>
                <TableCell align="right">{intFmt(wf.coins[symbol].lag.n_trades)}</TableCell>
                <TableCell align="right">{pct(wf.coins[symbol].lag.hit_rate, 0, false)}</TableCell>
                <TableCell align="right">{num(wf.coins[symbol].lag.sharpe, 1)}</TableCell>
                <TableCell align="right">{pct(wf.coins[symbol].lag.max_drawdown, 1, false)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </Box>
  );
}

/** Full results of one run: one tab per market regime, or the walk-forward view. */
function RunResults({ results }) {
  const names = Object.keys(results.regimes || {});
  const [selected, setSelected] = useState(0);
  const index = Math.min(selected, Math.max(names.length - 1, 0));

  if (results.walk_forward) {
    return <WalkForwardResult wf={results.walk_forward} />;
  }
  if (names.length === 0) {
    return <Alert severity="info">This run has no results.</Alert>;
  }
  const current = results.regimes[names[index]];
  return (
    <Box>
      {names.length > 1 && (
        <Tabs value={index} onChange={(event, value) => setSelected(value)} variant="scrollable" sx={{ mb: 2 }}>
          {names.map((name) => {
            const status = STATUS[results.regimes[name].assessment?.status];
            return (
              <Tab key={name} label={
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  {results.regimes[name].regime.label}
                  {status && <Chip size="small" label={status.label} color={status.severity} variant="outlined" />}
                </Box>
              } />
            );
          })}
        </Tabs>
      )}
      {names.length === 1 && (
        <Typography variant="subtitle1" sx={{ fontWeight: 600, color: 'text.primary' }}>{current.regime.label}</Typography>
      )}
      <RegimeResult key={names[index]} result={current} config={results.config} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 2 }}>
        {results.disclaimer}
      </Typography>
    </Box>
  );
}

export default RunResults;
