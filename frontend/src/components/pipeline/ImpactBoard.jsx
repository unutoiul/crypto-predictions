import { memo, useState } from 'react';
import { Box, TableCell, TableRow, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { localDateTime, pct } from '../../utils/format';
import { TF_NAME, barsToTime } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import { Delta } from '../common/values';
import { SideChip } from './shared';

const RESPONSE = {
  lagging: 'lagged behind',
  in_step: 'kept pace',
  ahead: 'overshot',
  opposite: 'went the other way',
};

/** Chance of a rise as a bar that grows from the middle: right for up, left for down. */
function ChanceBar({ value }) {
  const lean = Math.min(Math.abs(value - 0.5) * 2, 1) * 50;   // percent of the track, from the centre
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, justifyContent: 'flex-end' }}>
      <Box sx={{ position: 'relative', width: 96, height: 8, borderRadius: 4, bgcolor: 'divider' }}
        role="img" aria-label={`${pct(value, 0, false)} up`}>
        <Box sx={{ position: 'absolute', top: 0, bottom: 0, left: '50%', width: '1px', bgcolor: 'text.disabled' }} />
        <Box sx={{
          position: 'absolute', top: 0, bottom: 0, borderRadius: 4,
          bgcolor: value >= 0.5 ? 'chart.accent' : 'chart.negative',
          left: value >= 0.5 ? '50%' : `${50 - lean}%`, width: `${lean}%`,
        }} />
      </Box>
      <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums', minWidth: 124, textAlign: 'right' }}>
        {pct(value, 0, false)} up · {pct(1 - value, 0, false)} down
      </Typography>
    </Box>
  );
}

/**
 * Every coin at the latest Bitcoin impact: what it did in the impact bar and the chance of a rise
 * over the next twelve bars, most likely first. The whole board, whether or not the strategy trades it.
 */
function ImpactBoard({ timeframes, leader, refHorizon = 12 }) {
  const available = Object.keys(timeframes).filter((tf) => timeframes[tf].last_impact);
  const newest = [...available].sort((a, b) => timeframes[b].last_impact.time_ms - timeframes[a].last_impact.time_ms)[0];
  const [choice, setChoice] = useState('');
  const tf = available.includes(choice) ? choice : newest;
  if (!tf) return null;
  const board = timeframes[tf].last_impact;
  const spread = board.coins.length
    ? board.coins[0].chance_up - board.coins[board.coins.length - 1].chance_up : 0;
  return (
    <SectionCard
      title={`After the last ${leader} impact: every coin`}
      subtitle={`${TF_NAME[tf]} bars: ${leader} ${board.impact === 'up' ? 'jumped' : 'dropped'} ${pct(board.leader_move, 2)} in the bar that closed ${localDateTime(board.time_ms)}${board.age_bars ? `, ${board.age_bars} bar${board.age_bars === 1 ? '' : 's'} ago` : ', the bar that has just closed'}. The chance is for the next ${refHorizon} bars (${barsToTime(tf, refHorizon)}) from then.`}
      actions={available.length > 1 && (
        <ToggleButtonGroup size="small" exclusive value={tf} onChange={(event, value) => value && setChoice(value)} aria-label="Bars">
          {available.map((value) => <ToggleButton key={value} value={value} sx={{ minWidth: 52, textTransform: 'none' }}>{value}</ToggleButton>)}
        </ToggleButtonGroup>
      )}
    >
      <DataTable columns={[{ label: 'Coin', align: 'left' }, 'Chance of a rise', 'Moved in the impact bar',
        { label: 'Against its usual response', align: 'left' }, { label: 'Strategy', align: 'left' }]} maxHeight={420}>
        {board.coins.map((coin) => (
          <TableRow key={coin.symbol} hover>
            <TableCell>{coin.symbol}</TableCell>
            <TableCell align="right"><ChanceBar value={coin.chance_up} /></TableCell>
            <TableCell align="right"><Delta value={coin.coin_move} digits={2} /></TableCell>
            <TableCell>{RESPONSE[coin.response] || '–'}</TableCell>
            <TableCell>{coin.signal ? <SideChip side={coin.signal} variant="outlined" /> : <Typography variant="body2" color="text.secondary">not traded</Typography>}</TableCell>
          </TableRow>
        ))}
      </DataTable>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        The percentages are what forecasts like these turned out to be worth in the walk-forward test, so they stay
        close to 50% when the model has little skill. {spread < 0.05 && 'Here the most and the least likely coin are less than five points apart: the model does not tell them apart.'}
      </Typography>
    </SectionCard>
  );
}

export default memo(ImpactBoard);
