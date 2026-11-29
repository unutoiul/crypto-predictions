/** Pieces the four pipeline steps share: the trail across steps, saved-document lists, chips. */
import { useState } from 'react';
import { Alert, Box, Button, ButtonBase, Chip, IconButton, Paper, TableCell, TableRow, Tooltip, Typography } from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import DeleteIcon from '@mui/icons-material/Delete';
import { usePipeline } from '../../hooks/usePipeline';
import { SIDE, coinsText, entryShort, idTime, times } from '../../utils/pipeline';
import DataTable from '../common/DataTable';

/** BUY or SELL in the colour used for it everywhere. */
export function SideChip({ side, size = 'small', variant = 'filled' }) {
  const look = SIDE[side];
  if (!look) return <Typography component="span" variant="body2" color="text.secondary">–</Typography>;
  return <Chip size={size} variant={variant} color={look.color} label={look.label} sx={{ fontWeight: 600, minWidth: 54 }} />;
}

/** Whether a result passed the walk-forward test. */
export function EdgeChip({ edge }) {
  return edge
    ? <Chip size="small" color="success" label="Tested edge" />
    : <Chip size="small" variant="outlined" label="No tested edge" />;
}

const STEPS = [
  { key: 'analysis', title: 'Study', path: '/analysis' },
  { key: 'training', title: 'Training', path: '/training' },
  { key: 'strategy', title: 'Strategy', path: '/backtest' },
  { key: 'live', title: 'Live', path: '/live' },
];

function trailText(key, item, before) {
  if (key === 'live') return item ? 'signals of this strategy' : 'needs a strategy';
  if (!item) return before ? 'none made from it yet' : 'none yet';
  // the impact threshold and the entry are fixed by the study and used unchanged by every step after it
  if (key === 'analysis') {
    return `${item.coins?.length ?? 0} coins · impacts from ${times(item.threshold)} · entry ${entryShort(item.delay_minutes)} · ${item.start} → ${item.end}`;
  }
  if (key === 'training') return `${item.patterns} patterns tested · ${item.edges} with an edge`;
  return `${item.name ? `${item.name} · ` : ''}${item.built} of ${item.patterns} built · ${item.edges} with an edge`;
}

/** The bars a step carries: what was studied, trained, built, and so what is watched live. */
function trailBars(item) {
  const bars = item?.timeframes || [];
  return bars.length ? `Bars: ${bars.join(', ')}` : '';
}

/**
 * The chain in view: the study, the training made from it, the strategy built on that, and its
 * live signals. It is the same on every step tab; `current` is the step shown. Each box names the
 * bars that step carries, so a timeframe that drops out between two steps is seen where it drops.
 */
export function Trail({ current, onNavigate }) {
  const { chain } = usePipeline();
  const items = { ...chain, live: chain.strategy };
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'stretch', gap: 1, mb: 3 }} aria-label="Where this comes from">
      {STEPS.map((step, index) => {
        const item = items[step.key];
        const active = step.key === current;
        const text = trailText(step.key, item, index > 0 && Boolean(items[STEPS[index - 1].key]));
        return (
          <Box key={step.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, flex: { xs: '1 1 45%', md: '1 1 200px' }, minWidth: 0 }}>
            <ButtonBase onClick={() => onNavigate && onNavigate(step.path)} disabled={active || !onNavigate}
              sx={{ flex: 1, minWidth: 0, textAlign: 'left', borderRadius: 1 }} aria-current={active ? 'step' : undefined}>
              <Paper variant="outlined" sx={{
                px: 1.5, py: 1, width: '100%', height: '100%', borderColor: active ? 'primary.main' : 'divider',
                borderWidth: active ? 2 : 1, bgcolor: active ? 'background.paper' : 'background.default',
              }}>
                <Typography variant="caption" color={active ? 'primary' : 'text.secondary'} sx={{ fontWeight: 600 }} component="div">
                  {step.title}{item && step.key !== 'live' ? ` · ${idTime(item.id)}` : ''}
                </Typography>
                <Typography variant="body2" noWrap title={text}>{text}</Typography>
                <Typography variant="caption" color="text.secondary" noWrap component="div" sx={{ minHeight: 20 }}>
                  {trailBars(item)}
                </Typography>
              </Paper>
            </ButtonBase>
            {index < STEPS.length - 1 && <ArrowForwardIcon fontSize="small" color="disabled" sx={{ display: { xs: 'none', md: 'block' } }} />}
          </Box>
        );
      })}
    </Box>
  );
}

/**
 * Saved documents of one step, newest first. Clicking a row opens it below.
 * columns: [{ label, align, render(row) }]; the first column (when it was made) is added here.
 */
export function SavedList({ rows, columns, selectedId, onSelect, onDelete, busy, what }) {
  const [asking, setAsking] = useState('');
  return (
    <DataTable columns={[{ label: 'Made', align: 'left' }, ...columns.map(({ label, align }) => ({ label, align: align || 'right' })),
      { label: 'Delete', align: 'right' }]} maxHeight={300} nowrap={false}>
      {rows.map((row) => {
        const selected = row.id === selectedId;
        return (
          <TableRow key={row.id} hover selected={selected} onClick={() => onSelect(row.id)} sx={{ cursor: 'pointer' }}>
            <TableCell sx={{ whiteSpace: 'nowrap' }}>
              <Typography variant="body2" sx={{ fontWeight: selected ? 600 : 400 }}>{idTime(row.id)}</Typography>
              <Typography variant="caption" color="text.secondary">{row.id}</Typography>
            </TableCell>
            {columns.map((column) => (
              <TableCell key={column.label} align={column.align || 'right'}>{column.render(row)}</TableCell>
            ))}
            <TableCell align="right" sx={{ whiteSpace: 'nowrap' }} onClick={(event) => event.stopPropagation()}>
              {asking === row.id ? (
                <>
                  <Button size="small" color="error" onClick={() => { setAsking(''); onDelete(row.id); }}>Delete</Button>
                  <Button size="small" onClick={() => setAsking('')}>Keep</Button>
                </>
              ) : (
                <Tooltip title={`Delete this ${what}`} arrow>
                  <span>
                    <IconButton size="small" color="error" disabled={busy} aria-label={`Delete ${what} ${row.id}`}
                      onClick={() => setAsking(row.id)}>
                      <DeleteIcon fontSize="small" />
                    </IconButton>
                  </span>
                </Tooltip>
              )}
            </TableCell>
          </TableRow>
        );
      })}
    </DataTable>
  );
}

/** Coins of a saved document in a table cell. */
export const coinsCell = (row) => (
  <Tooltip title={(row.coins || []).join(', ')} arrow><span>{coinsText(row.coins)}</span></Tooltip>
);

/** Deleting a saved document: `run(id)` does it; a refusal (it is still used) ends up in `error`. */
export function useDelete(kind, what, remove, log) {
  const [error, setError] = useState('');
  const run = async (id) => {
    setError('');
    try {
      await remove(kind, id);
      if (log) log(`Deleted ${what} ${id}`, 'success');
    } catch (e) {
      setError(e.message);
    }
  };
  return { run, error, clear: () => setError('') };
}

/**
 * What a step tab shows when the chain in view has nothing at this step yet: the document it would
 * be made from is named, so it is clear why the report below is empty and what fills it.
 */
export function NothingYet({ what, from, action }) {
  return (
    <Alert severity="info" sx={{ mb: 3 }}>
      {from ? `No ${what} has been made from ${from} yet. ${action}` : `There is no ${what} yet. ${action}`}
    </Alert>
  );
}
