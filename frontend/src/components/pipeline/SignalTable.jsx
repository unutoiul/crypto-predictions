import { memo } from 'react';
import { Chip, TableCell, TableRow, Typography } from '@mui/material';
import { localDateTime, pct } from '../../utils/format';
import { SIGNAL_STATE, quote, signalStateText } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import { Delta } from '../common/values';
import { SideChip } from './shared';

const left = (label) => ({ label, align: 'left' });
const COLUMNS = [left('Signal time'), left('Bars'), left('Coin'), left('Buy or sell'), 'Chance', left('Pattern'), 'Entry', 'Stop',
  'Targets 1, 2, 3', left('What became of it'), 'Result after costs'];

/** Every signal of the watched bars, newest first, with what became of it. */
function SignalTable({ signals, selectedId, onSelect }) {
  if (signals.length === 0) {
    return <Typography variant="body2" color="text.secondary">No signal in the bars that are being watched.</Typography>;
  }
  return (
    <DataTable columns={COLUMNS} maxHeight={440}>
      {signals.map((signal) => {
        const state = SIGNAL_STATE[signal.state] || SIGNAL_STATE.open;
        const result = signal.result ?? signal.running;
        return (
          <TableRow key={signal.id} hover selected={signal.id === selectedId} onClick={() => onSelect(signal.id)}
            sx={{ cursor: 'pointer', opacity: signal.passes ? 1 : 0.6 }}>
            <TableCell>{localDateTime(signal.time_ms)}</TableCell>
            <TableCell>{signal.timeframe}</TableCell>
            <TableCell>{signal.symbol}</TableCell>
            <TableCell><SideChip side={signal.side} variant="outlined" /></TableCell>
            <TableCell align="right">{pct(signal.probability, 0, false)}</TableCell>
            <TableCell sx={{ whiteSpace: 'normal', minWidth: 200 }}>
              {signal.label}{!signal.passes && ' (below the model’s bar: not taken)'}
            </TableCell>
            <TableCell align="right">{quote(signal.entry)}</TableCell>
            <TableCell align="right">{quote(signal.stop)}</TableCell>
            <TableCell align="right">
              {signal.targets.map((target, i) => (
                <Typography key={i} component="span" variant="body2" sx={{ fontWeight: signal.targets_hit > i ? 600 : 400 }}>
                  {i > 0 && ' / '}{quote(target)}
                </Typography>
              ))}
            </TableCell>
            <TableCell><Chip size="small" variant="outlined" color={state.color} label={signalStateText(signal)} /></TableCell>
            <TableCell align="right">
              {result === null || result === undefined ? '–' : <Delta value={result} digits={2} />}
              {signal.result === null && signal.running !== null && (
                <Typography component="span" variant="caption" color="text.secondary"> so far</Typography>
              )}
            </TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

export default memo(SignalTable);
