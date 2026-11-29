/** Numbers derived from a run's results for the charts of the Training and Backtest tabs. */
const finite = (v) => v !== null && v !== undefined && Number.isFinite(v);
const MINUTES_PER_DAY = 1440;

export const sum = (values) => values.reduce((a, b) => a + b, 0);

export function mean(values) {
  const clean = values.filter(finite);
  return clean.length ? sum(clean) / clean.length : null;
}

/** Coins the thresholds are tuned on, in the configured order. */
export const smallCaps = (coins) => Object.keys(coins || {}).filter((s) => coins[s].group !== 'reference');

/**
 * Average compounded return per day behind a total return earned over `bars` one-minute bars.
 * Puts a three-week training period and a one-week test on the same footing.
 */
export function dailyGrowth(totalReturn, bars) {
  if (!finite(totalReturn) || !bars || totalReturn <= -1) return null;
  return Math.exp(Math.log1p(totalReturn) / (bars / MINUTES_PER_DAY)) - 1;
}

/**
 * Calibration tables of several models added up bin by bin.
 * Returns [{ lo, hi, count, share, predicted, observed }] for the bins that hold any rows.
 */
export function pooledCalibration(tables) {
  const usable = tables.filter((t) => t && t.count);
  if (usable.length === 0) return [];
  const { edges } = usable[0];
  const total = sum(usable.map((t) => sum(t.count)));
  const bins = [];
  for (let k = 0; k < edges.length - 1; k += 1) {
    const count = sum(usable.map((t) => t.count[k]));
    if (count > 0) {
      const weighted = (key) => sum(usable.map((t) => (t.count[k] ? t.count[k] * t[key][k] : 0))) / count;
      bins.push({
        lo: edges[k], hi: edges[k + 1], count, share: count / total,
        predicted: weighted('mean_predicted'), observed: weighted('positive_rate'),
      });
    }
  }
  return bins;
}

/** Share of a model's split gain that comes from inputs describing the leader (BTC), or null. */
export function leaderShare(importance) {
  const entries = Object.entries(importance || {});
  if (entries.length === 0) return null;
  return sum(entries.filter(([name]) => name.startsWith('leader_')).map(([, share]) => share));
}

/** The scenario the run calls "realistic", from a regime's baseline. */
export const realisticScenario = (base) =>
  (base.execution || []).find((s) => s.name === base.realistic_scenario) || null;
