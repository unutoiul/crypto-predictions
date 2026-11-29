import { memo, useState } from 'react';
import { Alert, Box, Grid, InputAdornment, TextField, Typography } from '@mui/material';
import { intFmt, num, pct, price } from '../../utils/format';
import { conviction, horizonLabel, tradePlan } from '../../utils/desk';
import SectionCard from '../common/SectionCard';
import { TileRow } from '../common/values';

const usd = (value) => `$${intFmt(value)}`;

function NumberField({ label, value, onChange, unit, step = 1, min = 0, help }) {
  return (
    <TextField size="small" type="number" label={label} value={value} helperText={help}
      onChange={(event) => onChange(event.target.value === '' ? '' : Number(event.target.value))}
      inputProps={{ step, min }} sx={{ width: 190 }}
      InputProps={unit ? { endAdornment: <InputAdornment position="end">{unit}</InputAdornment> } : undefined} />
  );
}

/**
 * Size a trade on the selected coin and check its arithmetic before entering: how much to buy
 * for a fixed loss at the stop, the win rate the plan needs, and the one the tested odds give.
 */
function TradePlanner({ item, horizon, forecast }) {
  const [account, setAccount] = useState(10000);
  const [risk, setRisk] = useState(1);
  const [stop, setStop] = useState(1);
  const [target, setTarget] = useState(2);

  const now = item?.horizons[String(horizon)];
  if (!item || !now) {
    return (
      <SectionCard title="Trade plan">
        <Typography color="text.secondary">Select a coin in the table above to plan a trade on it.</Typography>
      </SectionCard>
    );
  }
  const buckets = forecast.validation[String(horizon)].buckets.length;
  const cost = forecast.cost_bps / 1e4;
  const side = now.side;
  const tested = side === 'long' ? now.bucket_up_rate : 1 - now.bucket_up_rate;   // how often forecasts this confident were right
  const valid = [account, risk, stop, target].every((v) => typeof v === 'number' && v > 0);
  const plan = valid ? tradePlan({
    account, risk: risk / 100, stop, target, move: now.expected_move, cost, odds: tested, price: item.price, side,
  }) : null;
  const where = conviction(now.bucket, side, buckets);
  const hasEdge = now.status === 'edge';
  const worthIt = Boolean(plan) && plan.winChance > plan.breakEven;

  return (
    <SectionCard
      title={`Trade plan: ${side === 'long' ? 'long' : 'short'} ${item.symbol}, ${horizonLabel(horizon).toLowerCase()}`}
      subtitle="Decide the loss you accept before the entry, and let it set the size. The stop and the target are in multiples of the typical move over the horizon, so they adapt to how much this coin moves."
    >
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2 }}>
        <NumberField label="Account" value={account} onChange={setAccount} unit="USDT" step={500} />
        <NumberField label="Risk per trade" value={risk} onChange={setRisk} unit="%" step={0.25} help="lost if the stop is hit" />
        <NumberField label="Stop" value={stop} onChange={setStop} unit="× move" step={0.25} help={`1× = ${pct(now.expected_move, 2, false)}`} />
        <NumberField label="Target" value={target} onChange={setTarget} unit="× move" step={0.25} />
      </Box>
      {!plan ? (
        <Alert severity="info">Enter positive numbers to see the plan.</Alert>
      ) : (
        <>
          <TileRow tiles={[
            { label: 'Entry, stop, target', value: price(item.price), note: `stop ${price(plan.stopPrice)} · target ${price(plan.targetPrice)}` },
            { label: 'Position size', value: usd(plan.size), note: `${num(plan.size / item.price, 4)} ${item.symbol}${plan.capped ? ' (capped at the account)' : ''}` },
            { label: 'Loss if stopped', value: usd(plan.maxLoss), note: `${pct(plan.maxLoss / account, 2, false)} of the account, costs included` },
            { label: 'Win rate needed', value: pct(plan.breakEven, 0, false), note: `to break even at ${num(plan.rewardToRisk, 1)} : 1 after costs` },
            { label: 'Win rate expected', value: pct(plan.winChance, 0, false), note: `a guide: if the tested odds (${pct(tested, 0, false)} right) hold` },
            { label: 'Paid in the test', value: pct(now.bucket_net, 2), note: 'forecasts this confident, held for the horizon, after costs' },
          ]} />
          <Alert severity={hasEdge && worthIt ? 'success' : 'warning'} sx={{ mt: 2 }}>
            {hasEdge && worthIt && (
              <>This forecast is in a group that paid in the test ({where.text}), and the plan needs a lower win rate
                ({pct(plan.breakEven, 0, false)}) than the tested odds suggest ({pct(plan.winChance, 0, false)}). That is an
                average over many trades: any single one can lose the full risk.</>
            )}
            {hasEdge && !worthIt && (
              <>The forecast has a tested edge, but this plan asks for too much: it needs to win{' '}
                {pct(plan.breakEven, 0, false)} of the time and the tested odds give {pct(plan.winChance, 0, false)}. Costs
                are {pct(cost / (stop * now.expected_move), 0, false)} of the stop distance: widen the stop or lower the target.</>
            )}
            {!hasEdge && (
              <>No tested edge: forecasts like this one ({where.text}) did not make money reliably in the test, so the
                odds behind any plan on it are not dependable. Sizing a trade well cannot fix that. Skip it, or wait for
                a forecast marked “tested edge”.</>
            )}
          </Alert>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
            “Win rate expected” turns the tested odds of ending the horizon in profit into the chance of reaching the
            target before the stop, assuming steady drift and no gaps. It is a guide, not a measurement.
            {plan.capped && ' With this stop the risk budget would need a position larger than the account; without leverage the size is capped, so the loss at the stop is smaller than planned.'}
          </Typography>
        </>
      )}
    </SectionCard>
  );
}

export default memo(TradePlanner);
