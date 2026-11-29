import { useState } from 'react';
import { Alert, Box, InputAdornment, TextField, Typography } from '@mui/material';
import { intFmt, num, pct } from '../../utils/format';
import { SIDE, barsToTime, quote, signalPlan } from '../../utils/pipeline';
import SectionCard from '../common/SectionCard';
import { TileRow } from '../common/values';

const usd = (value) => `$${intFmt(value)}`;

function NumberField({ label, value, onChange, unit, step, help }) {
  return (
    <TextField size="small" type="number" label={label} value={value} helperText={help}
      onChange={(event) => onChange(event.target.value === '' ? '' : Number(event.target.value))}
      inputProps={{ step, min: 0 }} sx={{ width: 200 }}
      InputProps={{ endAdornment: <InputAdornment position="end">{unit}</InputAdornment> }} />
  );
}

/**
 * Size the selected signal before entering: how much to trade for a fixed loss at the stop, what
 * each target banks, and what the test says a trade like it has returned.
 */
function SignalPlan({ signal, item, weights, costBps }) {
  const [account, setAccount] = useState(10000);
  const [risk, setRisk] = useState(1);
  if (!signal) {
    return (
      <SectionCard title="Trade plan">
        <Typography color="text.secondary">Select a signal to size the trade and see what each level is worth.</Typography>
      </SectionCard>
    );
  }
  const cost = costBps / 1e4;
  const valid = [account, risk].every((value) => typeof value === 'number' && value > 0);
  const plan = valid ? signalPlan({
    account, risk: risk / 100, entry: signal.entry, stop: signal.stop, targets: signal.targets, weights, cost, side: signal.side,
  }) : null;
  const tested = item?.oos;
  const share = weights.map((w) => `${Math.round(w * 100)}%`);

  return (
    <SectionCard
      title={`Trade plan: ${SIDE[signal.side].label} ${signal.symbol}, ${signal.timeframe} bars`}
      subtitle="Decide the loss you accept before the entry and let it set the size. The levels are the strategy’s: the stop and the targets it was tested with, scaled to how much this coin moves."
    >
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2 }}>
        <NumberField label="Account" value={account} onChange={setAccount} unit="USDT" step={500} />
        <NumberField label="Risk per trade" value={risk} onChange={setRisk} unit="%" step={0.25} help="lost if the stop is hit" />
      </Box>
      {!plan ? (
        <Alert severity="info">Enter positive numbers to see the plan.</Alert>
      ) : (
        <>
          <TileRow tiles={[
            { label: 'Position size', value: usd(plan.size),
              note: `${num(plan.quantity, plan.quantity >= 100 ? 0 : 4)} ${signal.symbol}${plan.capped ? ' (capped at the account)' : ''}` },
            { label: 'Loss if stopped', value: usd(plan.lossAtStop), note: `stop ${quote(signal.stop)} · ${pct(plan.lossAtStop / account, 2, false)} of the account` },
            { label: `Target 1 banks`, value: usd(plan.gains[0]), note: `${share[0]} closed at ${quote(signal.targets[0])}` },
            { label: `Target 2 banks`, value: usd(plan.gains[1]), note: `${share[1]} closed at ${quote(signal.targets[1])}` },
            { label: `Target 3 banks`, value: usd(plan.gains[2]), note: `${share[2]} closed at ${quote(signal.targets[2])}` },
            { label: 'If all three are reached', value: usd(plan.bestCase), note: `${num(plan.rewardToRisk, 1)} times the loss at the stop, after costs` },
          ]} />
          {tested && tested.n > 0 && (
            <Alert severity={signal.edge ? 'success' : 'warning'} sx={{ mt: 2 }}>
              {signal.edge ? 'This pattern has a tested edge. ' : 'This pattern has no tested edge. '}
              On months not seen, trades like this one reached target 1 in {pct(tested.tp_rates[0], 0, false)} of cases,
              target 2 in {pct(tested.tp_rates[1], 0, false)} and target 3 in {pct(tested.tp_rates[2], 0, false)};{' '}
              {pct(tested.stop_rate, 0, false)} were stopped out. After costs the average trade made{' '}
              {pct(tested.net, 2)}: at this size that is {tested.net >= 0 ? 'a gain' : 'a loss'} of{' '}
              {usd(Math.abs(plan.size * tested.net))} a trade.
              {!signal.edge && ' Sizing a trade well cannot fix a signal that does not pay: treat this as a readout, not a recommendation.'}
            </Alert>
          )}
          {(!tested || tested.n === 0) && (
            <Alert severity="warning" sx={{ mt: 2 }}>
              In the backtest no month was worth trading this pattern, so there is no tested result behind these levels.
            </Alert>
          )}
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
            The trade is closed {barsToTime(signal.timeframe, signal.hold_bars)} after the signal at the latest.
            {signal.side === 'sell' && ' A sell needs a futures or margin account; on a spot account it means: do not hold this coin now.'}
            {plan.capped && ' With this stop the risk budget would need a position larger than the account; without leverage the size is capped, so the loss at the stop is smaller than planned.'}
          </Typography>
        </>
      )}
    </SectionCard>
  );
}

export default SignalPlan;
