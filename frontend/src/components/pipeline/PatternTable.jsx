import { Box, Checkbox, TableCell, TableRow, Tooltip, Typography } from '@mui/material';
import { intFmt, num, pct } from '../../utils/format';
import { patternId } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import { Delta } from '../common/values';
import { EdgeChip, SideChip } from './shared';

const left = (label) => ({ label, align: 'left' });
const BEFORE_COSTS = {
  label: 'Before costs, per trade', align: 'right',
  help: { meaning: 'The average result of the pattern’s trades on unseen months before the cost is taken off: what the pattern itself is worth.',
    example: '+0.01% before costs and −0.24% after: the pattern points the right way, the cost is larger.' },
};
const COLUMNS = [left('Pick'), left('Rank'), left('Bars'), left('Pattern'), left('Buy or sell'), 'Cases a day', 'Direction right',
  BEFORE_COSTS, 'After costs, per trade', 'Reliability', 'Months in profit', 'When the model agrees', left('Verdict')];

/**
 * Every pattern of the chosen timeframes in one list, best first: a tested edge first, then by
 * reliability. A pattern that no test month traded has no result at all and goes last.
 */
export function rankedPatterns(training, timeframe) {
  const rows = Object.entries(training.timeframes)
    .filter(([tf]) => timeframe === 'all' || tf === timeframe)
    .flatMap(([tf, info]) => info.patterns.map((row) => ({ ...row, timeframe: tf, id: patternId(tf, row.key) })));
  return rows.sort((a, b) => (Number(b.oos.edge) - Number(a.oos.edge)) || (Number(b.oos.n > 0) - Number(a.oos.n > 0))
    || ((b.oos.t_stat || 0) - (a.oos.t_stat || 0)));
}

export const PICKS_PER_TIMEFRAME = 2;

/**
 * The patterns sent to the backtest when nothing has been ticked yet: from every timeframe of the
 * training its patterns that paid, and at least its best few. Picking the best of one list over
 * all timeframes would leave the fast bars out: the same cost weighs most on them, so they rank
 * last, and a timeframe that is not picked here is never built and never watched live.
 */
export function defaultPicks(training, each = PICKS_PER_TIMEFRAME) {
  return Object.keys(training.timeframes).flatMap((tf) => {
    const ranked = rankedPatterns(training, tf).filter((row) => row.oos.n > 0);
    const paid = ranked.filter((row) => row.oos.edge);
    return (paid.length > each ? paid : ranked.slice(0, each)).map((row) => row.id);
  });
}

/**
 * The patterns of a training, ranked by what trading them returned on months the model had not
 * seen. Ticking a row puts it on the list for the backtest; clicking it opens its detail.
 */
function PatternTable({ rows, chosen, onToggle, openId, onOpen, cost = 0 }) {
  return (
    <DataTable columns={COLUMNS} maxHeight={520} nowrap={false}>
      {rows.map((row, index) => {
        const { oos, ml } = row;
        const months = oos.months ? `${Math.round((oos.months_positive || 0) * oos.months)} of ${oos.months}` : '–';
        return (
          <TableRow key={row.id} hover selected={row.id === openId} onClick={() => onOpen(row.id)} sx={{ cursor: 'pointer' }}>
            <TableCell padding="checkbox" onClick={(event) => event.stopPropagation()}>
              <Checkbox size="small" checked={chosen.has(row.id)} onChange={() => onToggle(row.id)}
                inputProps={{ 'aria-label': `Backtest ${row.label} on ${row.timeframe} bars` }} />
            </TableCell>
            <TableCell>{index + 1}</TableCell>
            <TableCell sx={{ whiteSpace: 'nowrap' }}>{row.timeframe}</TableCell>
            <TableCell sx={{ minWidth: 220 }}>
              <Tooltip title={row.description} arrow placement="top-start">
                <Typography variant="body2" component="span">{row.label}</Typography>
              </Tooltip>
            </TableCell>
            <TableCell><SideChip side={row.side} /></TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{num(row.per_day, 1)}</TableCell>
            <TableCell align="right">{pct(row.hit_rate, 0, false)}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{oos.n ? <Delta value={oos.net + cost} digits={3} /> : '–'}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}><Delta value={oos.net} digits={2} /></TableCell>
            <TableCell align="right">{oos.n ? num(oos.t_stat, 1) : '–'}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{months}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
              {ml.n ? (
                <Box component="span">
                  <Delta value={ml.net} digits={2} />
                  <Typography component="span" variant="caption" color="text.secondary"> · {intFmt(ml.n)} trades</Typography>
                </Box>
              ) : '–'}
            </TableCell>
            <TableCell><EdgeChip edge={oos.edge} /></TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

export default PatternTable;
