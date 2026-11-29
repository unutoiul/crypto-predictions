/** Helpers of the trade desk: how a forecast is described, and the arithmetic of a trade plan. */

export const HORIZON_LABEL = { 1: 'Next hour', 4: 'Next 4 hours', 24: 'Next 24 hours', 72: 'Next 3 days', 168: 'Next week' };
export const horizonLabel = (hours) => HORIZON_LABEL[hours] || `Next ${hours} hours`;

/**
 * Where a forecast sits among all the forecasts the model made in its test:
 * { rank (0 = most extreme), share (0..1 of forecasts at least this extreme), text }.
 */
export function conviction(bucket, side, buckets) {
  const rank = side === 'long' ? buckets - 1 - bucket : bucket;
  const share = (rank + 1) / buckets;
  const text = share > 0.3 ? 'near neutral' : `top ${Math.round(share * 100)}% ${side === 'long' ? 'bullish' : 'bearish'}`;
  return { rank, share, text };
}

/** Inverse of the standard normal distribution (Acklam's approximation, accurate to about 1e-9). */
export function normalQuantile(p) {
  const a = [-3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2, 1.38357751867269e2, -3.066479806614716e1, 2.506628277459239];
  const b = [-5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2, 6.680131188771972e1, -1.328068155288572e1];
  const c = [-7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996, 3.754408661907416];
  if (!(p > 0 && p < 1)) return p <= 0 ? -Infinity : Infinity;
  if (p < 0.02425) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (p > 1 - 0.02425) return -normalQuantile(1 - p);
  const q = p - 0.5;
  const r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q)
    / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

/**
 * Chance that a price reaches the target before the stop, when the chance of ending the horizon
 * in the trade's favour is `odds`. Stop and target are in units of the typical move over that
 * horizon. This is the textbook result for a random walk with a steady drift: with even odds
 * it gives stop / (stop + target), and better odds tilt it towards the target.
 */
export function targetFirst(odds, stop, target) {
  const z = normalQuantile(Math.min(Math.max(odds, 0.001), 0.999));
  if (Math.abs(z) < 1e-9) return stop / (stop + target);
  return (1 - Math.exp(2 * z * stop)) / (Math.exp(-2 * z * target) - Math.exp(2 * z * stop));
}

/**
 * A trade plan. Inputs: account and risk (fraction of the account lost if the stop is hit),
 * stop and target in units of `move` (the typical move, a fraction of price), `cost` (round
 * trip, a fraction) and `odds` (chance the trade ends the horizon in profit, before costs).
 */
export function tradePlan({ account, risk, stop, target, move, cost, odds, price, side }) {
  const stopDistance = stop * move;
  const targetDistance = target * move;
  const lossAtStop = stopDistance + cost;
  const gainAtTarget = targetDistance - cost;
  const wanted = (account * risk) / lossAtStop;
  const size = Math.min(wanted, account);            // spot: no more than the account
  const winChance = targetFirst(odds, stop, target);
  const direction = side === 'long' ? 1 : -1;
  return {
    stopPrice: price * (1 - direction * stopDistance),
    targetPrice: price * (1 + direction * targetDistance),
    size,
    capped: wanted > account,
    maxLoss: size * lossAtStop,
    breakEven: lossAtStop / (lossAtStop + gainAtTarget),
    winChance,
    rewardToRisk: gainAtTarget / lossAtStop,
  };
}
