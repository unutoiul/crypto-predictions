import { memo } from 'react';
import { TableCell, TableRow, Typography } from '@mui/material';
import { intFmt, localDateTime, num, pct } from '../../utils/format';
import { horizonLabel } from '../../utils/desk';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta } from '../common/values';

/**
 * Forecasts made since the models were trained, scored as their horizons pass. This is the
 * only record the models could not have been tuned to.
 */
function TrackRecord({ forecast, horizon }) {
  const recent = forecast.record[String(horizon)].recent;
  return (
    <SectionCard
      title="Record since training"
      subtitle={`Every forecast made after the models were trained (${forecast.created_at.slice(0, 10)}), scored once its horizon has passed. The walk-forward test chose which confidence groups count as signals; this record shows whether they keep paying on hours nobody had seen.`}
    >
      <DataTable columns={['Horizon', 'Forecasts scored', 'Skill (AUC)', 'Signals taken', 'Signals right', 'After costs, per trade', 'Signals still open']}>
        {forecast.horizons.map((hours) => {
          const record = forecast.record[String(hours)];
          return (
            <TableRow key={hours} hover selected={hours === horizon}>
              <TableCell>{horizonLabel(hours)}</TableCell>
              <TableCell align="right">{intFmt(record.scored)}</TableCell>
              <TableCell align="right">{num(record.auc, 3)}</TableCell>
              <TableCell align="right">{intFmt(record.signals)}</TableCell>
              <TableCell align="right">{pct(record.hit_rate, 0, false)}</TableCell>
              <TableCell align="right"><Delta value={record.net} digits={2} /></TableCell>
              <TableCell align="right">{intFmt(record.pending)}</TableCell>
            </TableRow>
          );
        })}
      </DataTable>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        A handful of scored signals proves nothing either way. Judge the record once it holds a few hundred, and
        retrain every month or two so the models keep up with the market: retraining starts a new record.
      </Typography>

      <SectionTitle title={`Latest signals, ${horizonLabel(horizon).toLowerCase()}`} />
      {recent.length === 0 ? (
        <Typography variant="body2" color="text.secondary">
          No forecast at this horizon has been confident enough to count as a signal since training.
        </Typography>
      ) : (
        <DataTable columns={[{ label: 'Made', align: 'left' }, { label: 'Coin', align: 'left' }, { label: 'Side', align: 'left' },
          'Probability of a rise', 'Move that followed', 'After costs']} maxHeight={320}>
          {recent.map((row) => (
            <TableRow key={`${row.time_ms}-${row.symbol}`} hover>
              <TableCell>{localDateTime(row.time_ms)}</TableCell>
              <TableCell>{row.symbol}</TableCell>
              <TableCell>{row.side === 'long' ? 'Long' : 'Short'}</TableCell>
              <TableCell align="right">{pct(row.p_up, 0, false)}</TableCell>
              <TableCell align="right">{row.move === null ? 'open' : <Delta value={row.move} digits={2} />}</TableCell>
              <TableCell align="right">{row.net === null ? '–' : <Delta value={row.net} digits={2} />}</TableCell>
            </TableRow>
          ))}
        </DataTable>
      )}
    </SectionCard>
  );
}

export default memo(TrackRecord);
