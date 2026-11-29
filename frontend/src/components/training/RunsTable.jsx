import { Box, Chip, IconButton, TableCell, TableRow, Tooltip, Typography } from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import api from '../../services/api';
import { thr } from '../../utils/format';
import { STATUS } from '../../utils/status';
import { explain } from '../../utils/termHelp';
import DataTable from '../common/DataTable';
import { Delta } from '../common/values';

const COLUMNS = [
  'Run',
  { label: 'Scope and verdict' },
  'Lag, paper fills',
  'Lag, realistic fills',
  'Buy-and-hold',
  { label: 'Actions', align: 'right', help: explain('Tools for this saved test.', 'Open the report to see the full results.') },
].map((column, i) => (typeof column === 'string' ? { label: column, align: i === 0 ? 'left' : 'right' } : column));

/** The lines shown for a run: one per regime, or one for a walk-forward. */
function scopeRows(run) {
  const wf = run.walk_forward;
  if (wf) {
    return [{
      key: 'wf', label: `Walk-forward ${wf.start} → ${wf.end}`, status: wf.status, paper: wf.mean_oos_return,
      realistic: wf.mean_realistic_return ?? null, bh: wf.mean_bh_return,
    }];
  }
  return run.regimes.map((r) => ({
    key: r.name, label: r.label, status: r.status, paper: r.paper_return, realistic: r.realistic_return,
    bh: r.bh_return, entry: r.entry, hold: r.hold,
  }));
}

// every line has the same height, so the number columns stay level with the labels
const lines = (rows, render) => rows.map((row) => <Box key={row.key} sx={{ minHeight: 26 }}>{render(row)}</Box>);

/** Saved runs, newest first. Clicking a row opens its results below. */
function RunsTable({ runs, selectedId, onSelect, onDelete, busy }) {
  return (
    <DataTable columns={COLUMNS} maxHeight={320} nowrap={false}>
      {runs.map((run) => {
        const rows = scopeRows(run);
        const selected = run.run_id === selectedId;
        return (
          <TableRow key={run.run_id} hover selected={selected} onClick={() => onSelect(run.run_id)}
            sx={{ cursor: 'pointer', verticalAlign: 'top' }}>
            <TableCell>
              <Typography variant="body2" sx={{ fontWeight: selected ? 600 : 400 }}>{run.run_id}</Typography>
              <Typography variant="caption" color="text.secondary">
                {(run.created_at || '').slice(0, 16).replace('T', ' ')} UTC · {run.selection === 'validation' ? 'validation' : 'in-sample'} · {run.feature_set}
              </Typography>
            </TableCell>
            <TableCell>
              {rows.map((row) => (
                <Box key={row.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, minHeight: 26 }}>
                  <Typography variant="body2">{row.label}</Typography>
                  {STATUS[row.status] && (
                    <Chip size="small" variant="outlined" color={STATUS[row.status].severity} label={STATUS[row.status].label} />
                  )}
                  {row.entry !== undefined && (
                    <Typography variant="caption" color="text.secondary">{thr(row.entry)} / {thr(row.hold)}</Typography>
                  )}
                </Box>
              ))}
            </TableCell>
            <TableCell align="right">{lines(rows, (row) => <Delta value={row.paper} />)}</TableCell>
            <TableCell align="right">{lines(rows, (row) => (row.realistic === null ? '–' : <Delta value={row.realistic} />))}</TableCell>
            <TableCell align="right">{lines(rows, (row) => <Delta value={row.bh} />)}</TableCell>
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
              <Tooltip title="Open the full HTML report" arrow>
                <IconButton size="small" component="a" href={api.reportUrl(run.run_id)} target="_blank" rel="noreferrer"
                  onClick={(e) => e.stopPropagation()} aria-label={`Open report of ${run.run_id}`}>
                  <OpenInNewIcon fontSize="small" />
                </IconButton>
              </Tooltip>
              <Tooltip title="Delete this run and its models" arrow>
                <span>
                  <IconButton size="small" color="error" disabled={busy} aria-label={`Delete run ${run.run_id}`}
                    onClick={(e) => { e.stopPropagation(); onDelete(run.run_id); }}>
                    <DeleteIcon fontSize="small" />
                  </IconButton>
                </span>
              </Tooltip>
            </TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

export default RunsTable;
