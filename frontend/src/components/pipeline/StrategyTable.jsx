import { TableCell, TableRow, Tooltip, Typography } from '@mui/material';
import { intFmt, num, pct } from '../../utils/format';
import { barsToTime, times } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import { Delta } from '../common/values';
import { EdgeChip, SideChip } from './shared';

const left = (label) => ({ label, align: 'left' });
const COLUMNS = [left('Bars'), left('Pattern'), left('Buy or sell'), 'Stop', 'Targets 1, 2, 3', 'Close after',
  'Trades', 'Trades won', 'Targets reached', 'Stopped out', 'After costs, per trade', 'Reliability', left('Verdict')];

/** Distance of a level from the entry for a typical coin, signed the way the price has to move. */
export const levelMove = (item, distance, isStop) => (item.side === 'buy' ? 1 : -1) * (isStop ? -1 : 1) * distance;

function Level({ item, distance, multiple, isStop }) {
  return (
    <Tooltip arrow title={`${times(multiple)} the coin's typical move over ${item.ladder.hold_bars} bars`}>
      <span>{pct(levelMove(item, distance, isStop), 2)}</span>
    </Tooltip>
  );
}

/**
 * The strategies of a backtest, one per pattern and timeframe: the trade plan the search picked
 * and what trading the walk-forward plans returned on months not seen. Clicking a row opens it.
 */
function StrategyTable({ items, openKey, onOpen }) {
  return (
    <DataTable columns={COLUMNS} maxHeight={480} nowrap={false}>
      {items.map((item) => {
        const key = `${item.timeframe}|${item.pattern}`;
        if (item.status !== 'ok') {
          return (
            <TableRow key={key}>
              <TableCell>{item.timeframe}</TableCell>
              <TableCell>{item.label}</TableCell>
              <TableCell colSpan={11}><Typography variant="body2" color="text.secondary">Not built: {item.note}.</Typography></TableCell>
            </TableRow>
          );
        }
        const { oos, ladder, typical } = item;
        return (
          <TableRow key={key} hover selected={key === openKey} onClick={() => onOpen(key)} sx={{ cursor: 'pointer' }}>
            <TableCell sx={{ whiteSpace: 'nowrap' }}>{item.timeframe}</TableCell>
            <TableCell sx={{ minWidth: 190 }}>{item.label}</TableCell>
            <TableCell><SideChip side={item.side} /></TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
              <Level item={item} distance={typical.stop} multiple={ladder.stop_x} isStop />
            </TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
              {[0, 1, 2].map((i) => (
                <span key={i}>
                  {i > 0 && ' / '}
                  <Level item={item} distance={typical.targets[i]} multiple={ladder.targets_x[i]} />
                </span>
              ))}
            </TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{barsToTime(item.timeframe, ladder.hold_bars)}</TableCell>
            <TableCell align="right">{intFmt(oos.n)}</TableCell>
            <TableCell align="right">{pct(oos.win_rate, 0, false)}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
              {oos.n ? oos.tp_rates.map((rate) => pct(rate, 0, false)).join(' / ') : '–'}
            </TableCell>
            <TableCell align="right">{pct(oos.stop_rate, 0, false)}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}><Delta value={oos.net} digits={2} /></TableCell>
            <TableCell align="right">{oos.n ? num(oos.t_stat, 1) : '–'}</TableCell>
            <TableCell><EdgeChip edge={item.edge} /></TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

export default StrategyTable;
