/** Words and arithmetic shared by the four pipeline steps. */

/** The timeframes, shortest first, with the length of a bar in seconds. Studies saved earlier may carry 30m and 1h. */
export const TF_SECONDS = { '1s': 1, '1m': 60, '5m': 300, '10m': 600, '15m': 900, '30m': 1800, '1h': 3600 };
export const TF_NAME = {
  '1s': '1-second', '1m': '1-minute', '5m': '5-minute', '10m': '10-minute', '15m': '15-minute', '30m': '30-minute', '1h': '1-hour',
};
/** One-second bars are stored and studied apart from the one-minute bars the other timeframes are built from. */
export const baseOf = (timeframes) => ((timeframes || []).includes('1s') ? '1s' : '1m');

/** Background jobs of the three long steps, as the server names them. */
export const JOB_KIND = { analysis: 'study', training: 'patterns', strategy: 'strategy' };

/** How a direction is written and coloured everywhere. */
export const SIDE = {
  buy: { label: 'BUY', color: 'success', verb: 'buy' },
  sell: { label: 'SELL', color: 'error', verb: 'sell' },
};

/** A number of bars as clock time: 30 min, 6 h, 2 days. */
export function barsToTime(timeframe, bars) {
  return secondsToTime((TF_SECONDS[timeframe] || 0) * bars);
}

/** A number of seconds as clock time: 12 s, 5 min, 2 h. */
export function secondsToTime(seconds) {
  if (seconds < 120 && seconds % 60 !== 0) return `${seconds} s`;
  const minutes = seconds / 60;
  if (minutes < 120) return `${Number(minutes.toFixed(1))} min`;
  if (minutes < 48 * 60) return `${Number((minutes / 60).toFixed(1))} h`;
  return `${Number((minutes / 1440).toFixed(1))} days`;
}

/** When a saved document was made, from its id (a-20261129-150553 -> 2026-11-29 15:05 UTC). */
export function idTime(id) {
  const match = /^[ats]-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/.exec(id || '');
  return match ? `${match[1]}-${match[2]}-${match[3]} ${match[4]}:${match[5]} UTC` : '';
}

/** "ETH, SOL, XRP and 10 more". */
export function coinsText(coins, show = 3) {
  if (!coins || coins.length === 0) return '–';
  if (coins.length <= show + 1) return coins.join(', ');
  return `${coins.slice(0, show).join(', ')} and ${coins.length - show} more`;
}

/** A multiple of the typical move: 1.5× */
export const times = (value, digits = 2) => (Number.isFinite(value) ? `${Number(value.toFixed(digits))}×` : '–');

/**
 * When a trade is entered after the impact bar closed, in seconds. The study fixes it and every
 * later step uses it. `item` is the settings or the list entry of a study, training or strategy:
 * older ones give the delay in minutes, and the oldest (a minute after the close) not at all.
 */
export function entryDelay(item) {
  if (Number.isFinite(item?.delay_seconds)) return item.delay_seconds;
  return 60 * (Number.isFinite(item?.delay_minutes) ? item.delay_minutes : 1);
}
export const entryShort = (item) => (entryDelay(item) === 0 ? 'at the close' : `${secondsToTime(entryDelay(item))} after`);
export function entryText(item) {
  const delay = entryDelay(item);
  if (delay === 0) return 'at the close of the bar';
  if (delay === 60) return 'a minute after the bar closes';
  if (delay === 1) return 'a second after the bar closes';
  return delay % 60 === 0 ? `${delay / 60} minutes after the bar closes` : `${delay} seconds after the bar closes`;
}

/** Key of a pattern on a timeframe, used to remember which ones are chosen for the backtest. */
export const patternId = (timeframe, key) => `${timeframe}|${key}`;
export const splitPatternId = (id) => {
  const [timeframe, pattern] = id.split('|');
  return { timeframe, pattern };
};

/** One line that says what a tested result is worth. */
export function verdictText(edge) {
  return edge ? 'Tested edge' : 'No tested edge';
}

/** A price with enough digits for a coin worth thousands and one worth a millionth of a dollar. */
export function quote(value) {
  if (value === null || value === undefined || !Number.isFinite(value)) return '–';
  if (value >= 1000) return `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return `$${value.toLocaleString(undefined, { minimumSignificantDigits: 4, maximumSignificantDigits: 5 })}`;
}

/** How a live signal's state reads on screen. */
export const SIGNAL_STATE = {
  new: { label: 'New', color: 'primary' },
  open: { label: 'Open', color: 'info' },
  target: { label: 'All targets reached', color: 'success' },
  stopped: { label: 'Stopped out', color: 'error' },
  even: { label: 'Stopped at the entry', color: 'default' },
  timed: { label: 'Time ran out', color: 'default' },
};

export function signalStateText(signal) {
  const base = SIGNAL_STATE[signal.state]?.label || signal.state;
  if (signal.state === 'open' && signal.targets_hit > 0) return `Open · target ${signal.targets_hit} reached`;
  if (['stopped', 'even', 'timed'].includes(signal.state) && signal.targets_hit > 0) {
    return `${base} after target ${signal.targets_hit}`;
  }
  return base;
}

/**
 * Size one signal and price its outcomes.
 * `risk` is the fraction of the account lost if the stop is hit; `cost` the round trip, a fraction.
 * `weights` are the shares of the position closed at target 1, 2 and 3.
 */
export function signalPlan({ account, risk, entry, stop, targets, weights, cost, side }) {
  const direction = side === 'buy' ? 1 : -1;
  const stopLoss = Math.abs(entry - stop) / entry + cost;        // share of the position lost at the stop
  const wanted = (account * risk) / stopLoss;
  const size = Math.min(wanted, account);                        // without leverage: no more than the account
  const moves = targets.map((target) => direction * (target / entry - 1));
  const banked = moves.map((move, i) => weights[i] * move);      // share of the position gained at each target
  const best = banked.reduce((sum, value) => sum + value, 0) - cost;
  return {
    size,
    capped: wanted > account,
    quantity: size / entry,
    lossAtStop: size * stopLoss,
    stopShare: stopLoss,
    gains: banked.map((value) => size * value),
    bestCase: size * best,
    rewardToRisk: best / stopLoss,
    afterFirst: size * (banked[0] - cost),                       // first target, the rest closed at the entry
  };
}
