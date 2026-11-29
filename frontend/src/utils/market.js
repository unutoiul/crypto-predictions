/** Reading the market screen: liquidity tiers, reactions to the leaders, filters and sorting. */

export const TIERS = {
  high: { label: 'High', range: 'the 10 most traded coins' },
  mid: { label: 'Mid', range: 'ranks 11 to 50' },
  low: { label: 'Low', range: 'rank 51 and below' },
};

/** The paper picked its small caps from the 50 least traded coins. */
export const BOTTOM = 50;

const REACTIONS = {
  lagged: 'Still follows the leader a minute after it moved: the delayed reaction the paper describes.',
  slow: 'Answers the leader two or more minutes after it moved: the number is the minute of the strongest answer.',
  immediate: 'Moves with the leader in the same minute; nothing is left one minute later.',
  mixed: 'Correlated with the leader, but neither clearly at once nor clearly late.',
  none: 'No correlation above the noise floor in the measured minutes.',
};

/** One verdict per coin from its read-out against each chosen leader (all of them when none is named). */
function reaction(lag, leaders) {
  if (!lag) return null;
  const reads = Object.entries(lag.leaders).filter(([leader]) => !leaders || leaders.includes(leader));
  if (!reads.length) return null;
  const late = reads.filter(([, read]) => read.kind === 'lagged' || read.kind === 'slow');
  if (late.length) {
    const when = late.map(([leader, read]) => `${leader} +${read.kind === 'lagged' ? 1 : read.peak_lag} min`);
    const slow = late.every(([, read]) => read.kind === 'slow');
    return { key: 'lagged', label: `Late · ${when.join(' & ')}`, help: slow ? REACTIONS.slow : REACTIONS.lagged };
  }
  if (reads.some(([, read]) => read.kind === 'immediate')) return { key: 'immediate', label: 'At once', help: REACTIONS.immediate };
  if (reads.every(([, read]) => read.kind === 'none')) return { key: 'none', label: 'No clear link', help: REACTIONS.none };
  return { key: 'mixed', label: 'Mixed', help: REACTIONS.mixed };
}

/**
 * The ranked coins, each joined with its lead-lag read-out when the scan has one.
 * `leaders` are the lead assets that are ticked: the reaction is read against those only.
 */
export function marketRows(universe, scan, leaders) {
  return (universe?.coins || []).map((coin) => {
    const lag = scan?.results?.[coin.symbol];
    return { ...coin, lag, reaction: reaction(lag, leaders), skipped: scan?.skipped?.[coin.symbol] };
  });
}

/**
 * The ranking as a single lead asset sees it. The server sets every lead asset of the paper apart
 * (BTC and ETH); where only `leader` leads, the others are coins like any other and take their rank.
 */
export function rankedCoins(universe, leader) {
  if (!universe) return [];
  const [high, mid] = universe.tier_cuts;
  return [...universe.leaders.filter((coin) => coin.symbol !== leader), ...universe.coins]
    .sort((a, b) => b.trades_24h - a.trades_24h || a.symbol.localeCompare(b.symbol))
    .map((coin, index) => ({ ...coin, rank: index + 1, tier: index < high ? 'high' : index < mid ? 'mid' : 'low' }));
}

/** How many coins each liquidity tier holds. */
export const tierCounts = (rows) =>
  Object.fromEntries(Object.keys(TIERS).map((tier) => [tier, rows.filter((row) => row.tier === tier).length]));

export const isLate = (row) => row.reaction?.key === 'lagged';

/** `tier` is all, high, mid, low, or bottom (the least traded coins). */
export function filterRows(rows, { tier, lateOnly, query }) {
  const text = query.trim().toUpperCase();
  return rows.filter((row) =>
    (tier === 'all' || (tier === 'bottom' ? row.rank > rows.length - BOTTOM : row.tier === tier))
    && (!lateOnly || isLate(row))
    && (!text || row.symbol.includes(text)));
}

const PLAIN = {
  rank: (row) => row.rank,
  symbol: (row) => row.symbol,
  change: (row) => row.change_pct_24h,
  volume: (row) => row.quote_volume_24h,
  trades: (row) => row.trades_24h,
  quiet: (row) => row.lag?.quiet_pct,
};

/** Sort keys are a column name, or `LEADER:field` for a lead-lag column. */
function sortValue(row, key) {
  const [leader, field] = key.split(':');
  return field ? row.lag?.leaders[leader]?.[field] : PLAIN[key](row);
}

/** Coins that have not been measured go last in either direction. */
export function sortRows(rows, { key, direction }) {
  const sign = direction === 'asc' ? 1 : -1;
  const missing = (value) => value === undefined || value === null;
  return [...rows].sort((a, b) => {
    const x = sortValue(a, key);
    const y = sortValue(b, key);
    if (missing(x) || missing(y)) return missing(x) - missing(y);
    return sign * (typeof x === 'string' ? x.localeCompare(y) : x - y);
  });
}

export function median(values) {
  const sorted = values.filter((value) => Number.isFinite(value)).sort((a, b) => a - b);
  if (!sorted.length) return null;
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}
