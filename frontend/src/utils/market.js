/** Reading the coin ranking: liquidity tiers, filters and sorting. */

export const TIERS = {
  high: { label: 'High', range: 'the 10 most traded coins' },
  mid: { label: 'Mid', range: 'ranks 11 to 50' },
  low: { label: 'Low', range: 'rank 51 and below' },
};

/** The least traded coins, as one filter. */
export const BOTTOM = 50;

/**
 * The ranking as a single lead asset sees it. The server sets BTC and ETH apart as lead assets;
 * where only `leader` leads, the other is a coin like any other and takes its rank.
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

/** `tier` is all, high, mid, low, or bottom (the least traded coins). */
export function filterRows(rows, { tier, query }) {
  const text = query.trim().toUpperCase();
  return rows.filter((row) =>
    (tier === 'all' || (tier === 'bottom' ? row.rank > rows.length - BOTTOM : row.tier === tier))
    && (!text || row.symbol.includes(text)));
}

const SORT_VALUE = {
  rank: (row) => row.rank,
  symbol: (row) => row.symbol,
  price: (row) => row.price,
  change: (row) => row.change_pct_24h,
  volume: (row) => row.quote_volume_24h,
  trades: (row) => row.trades_24h,
};

/** Rows without a value go last in either direction. */
export function sortRows(rows, { key, direction }) {
  const sign = direction === 'asc' ? 1 : -1;
  const missing = (value) => value === undefined || value === null;
  return [...rows].sort((a, b) => {
    const x = SORT_VALUE[key](a);
    const y = SORT_VALUE[key](b);
    if (missing(x) || missing(y)) return missing(x) - missing(y);
    return sign * (typeof x === 'string' ? x.localeCompare(y) : x - y);
  });
}
