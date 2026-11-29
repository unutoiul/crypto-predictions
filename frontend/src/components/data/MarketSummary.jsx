import { Box, Checkbox, Paper, Typography } from '@mui/material';
import { compact, intFmt, num, pValue, price } from '../../utils/format';
import { isLate, median } from '../../utils/market';
import { Delta, StatTile } from '../common/values';

const MINUTES_PER_DAY = 1440;
const tileGrid = { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 1.5 };

/** Median trades a minute of one liquidity tier. */
const perMinute = (rows, tier) => {
  const value = median(rows.filter((row) => row.tier === tier).map((row) => row.trades_24h / MINUTES_PER_DAY));
  return value === null ? '–' : value < 10 ? num(value, 1) : intFmt(value);
};

/** One leading asset, with the switch that adds its candles to the download. */
function LeaderCard({ leader, included, onToggle }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, display: 'flex', alignItems: 'center', gap: 1 }}>
      <Checkbox checked={included} onChange={() => onToggle(leader.symbol)} sx={{ p: 0.5 }}
        inputProps={{ 'aria-label': `Download ${leader.pair} with the selection` }} />
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Typography component="div" sx={{ fontWeight: 600 }}>
          {leader.pair}{' '}
          <Typography component="span" variant="caption" color="text.secondary">lead asset</Typography>
        </Typography>
        <Typography variant="caption" color="text.secondary" component="div">
          24h volume ${compact(leader.quote_volume_24h)} · {compact(leader.trades_24h)} trades
          ({intFmt(leader.trades_24h / MINUTES_PER_DAY)} a minute)
        </Typography>
      </Box>
      <Box sx={{ textAlign: 'right' }}>
        <Typography sx={{ fontSize: 18, fontWeight: 600, lineHeight: 1.3 }}>{price(leader.price)}</Typography>
        <Typography variant="body2"><Delta value={leader.change_pct_24h / 100} digits={2} /></Typography>
      </Box>
    </Paper>
  );
}

/** Headline numbers of the market screen and the two leading assets. */
function MarketSummary({ universe, rows, scan, scanning, includedLeaders, onToggleLeader }) {
  const leaderVolume = universe.leaders.reduce((total, leader) => total + leader.quote_volume_24h, 0);
  const leftOut = universe.left_out.pegged + universe.left_out.tokenised;
  const late = rows.filter(isLate);
  const lateInLowTier = late.filter((row) => row.tier === 'low').length;
  const lateQuiet = median(late.map((row) => row.lag.quiet_pct));
  const test = scan?.liquidity_test;
  const pending = scanning ? 'measuring…' : 'not measured yet';

  return (
    <>
      <Box sx={{ ...tileGrid, mb: 1.5 }}>
        <StatTile label="Coins trading" value={intFmt(universe.count)}
          note={`${leftOut} pegged or tokenised assets left out`} />
        <StatTile label="24h volume" value={`$${compact(universe.quote_volume_24h)}`}
          note={`${universe.leaders.map((l) => l.symbol).join(' + ')}: ${num((leaderVolume / universe.quote_volume_24h) * 100, 0)}% of it`} />
        <StatTile label="Median trades a minute"
          value={`${perMinute(rows, 'high')} · ${perMinute(rows, 'mid')} · ${perMinute(rows, 'low')}`}
          note="high · mid · low liquidity tier" />
        <StatTile label="Reacting late" value={scan ? `${late.length} coins` : '–'}
          note={!scan ? pending : late.length
            ? `${lateInLowTier} in the low tier · ${num(lateQuiet, 0)}% of their minutes without a trade`
            : 'none in the measured minutes'} />
        <StatTile label="Trade count vs reaction speed" value={test?.r != null ? `r = ${num(test.r)}` : '–'}
          note={test?.r != null ? `${test.n} coins, p = ${pValue(test.p)} · paper: 0.56 bull, 0.48 bear` : pending} />
      </Box>
      <Box sx={{ ...tileGrid, gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
        {universe.leaders.map((leader) => (
          <LeaderCard key={leader.symbol} leader={leader} included={includedLeaders.includes(leader.symbol)}
            onToggle={onToggleLeader} />
        ))}
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.75, mb: 2 }}>
        The paper tests whether a lead asset&apos;s one-minute return predicts each coin&apos;s next minute. A ticked
        lead asset is downloaded with your selection, so its candles cover the same dates. Only ticked lead assets
        have columns in the table, and a coin&apos;s reaction is read against them alone.
        {scan?.leader_corr != null && (
          <> {scan.leaders.join(' and ')} themselves correlate at {num(scan.leader_corr)} in the same minute, so a
          coin that lags one usually lags the other.</>
        )}
      </Typography>
    </>
  );
}

export default MarketSummary;
