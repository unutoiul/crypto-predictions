/** Plain-language names for the engine's configuration entries, built from what each one does. */
const percent = (fraction) => `${Number((fraction * 100).toFixed(2))}%`;

/** An execution scenario: where the order fills and which costs are charged. */
export function scenarioLabel(spec) {
  if (!spec) return '';
  if (spec.fill !== 'next_open') return 'Signal bar’s close (paper)';
  const parts = ['Next open'];
  if (spec.half_spread) parts.push('spread');
  if (spec.delay_bars) parts.push(`${spec.delay_bars} min delay`);
  if (spec.notional_usdt) parts.push(`$${Number(spec.notional_usdt).toLocaleString()} orders`);
  return parts.join(' + ');
}

/** An exit rule: what closes a position. */
export function exitLabel(spec) {
  if (!spec) return '';
  if (spec.type === 'model') return 'Hold model decides (paper)';
  const unit = spec.atr ? ' ATR' : '';
  const size = (value) => (spec.atr ? `${value}${unit}` : percent(value));
  if (spec.trailing) return `Trailing stop ${size(spec.sl)}`;
  if (spec.tp1 !== undefined) return `Targets ${size(spec.tp1)} then ${size(spec.tp)}, stop ${size(spec.sl)}`;
  if (spec.tp !== undefined && spec.sl !== undefined) return `Target ${size(spec.tp)}, stop ${size(spec.sl)}`;
  return `Sell after ${spec.timeout} min`;
}

/** A control experiment: the same procedure with the signal removed or replaced. */
export function controlLabel(name, leader = 'BTC') {
  return {
    baseline: `${leader} and the coin (baseline)`,
    shuffled_btc: `${leader} shifted in time`,
    random_labels: 'Random labels',
    alt_only: 'Coin’s own return only',
    leader_only: `${leader}’s return only`,
    eth_leader: 'ETH as the leader',
  }[name] || name;
}

/** A model input. */
export function featureLabel(name, leader = 'BTC') {
  const who = name.startsWith('leader_') ? leader : 'coin';
  const rest = name.replace(/^(leader|alt)_/, '');
  const lagged = rest.match(/^ret_(\d+)$/);
  if (lagged) return `${who} return, ${lagged[1]} min ago`;
  if (rest === 'ret_sum5') return `${who} return, last 5 min`;
  if (rest === 'vol_15') return `${who} volatility, 15 min`;
  if (rest === 'log_trades_1') return 'coin trade count';
  if (name === 'catch_up_gap5') return `gap to ${leader}, last 5 min`;
  return name;
}
