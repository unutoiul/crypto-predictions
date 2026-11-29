import { useEffect, useMemo, useState } from 'react';
import {
  Box,
  Checkbox,
  Chip,
  InputAdornment,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TableSortLabel,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import SearchIcon from '@mui/icons-material/Search';
import { heatCell, xcorrEdgesAbove } from '../../theme/heat';
import { compact, intFmt, num, price, utcDateTime } from '../../utils/format';
import { BOTTOM, TIERS, filterRows, isLate, sortRows } from '../../utils/market';
import { explain } from '../../utils/termHelp';
import HelpLabel from '../common/HelpLabel';
import { HeatLegend, heatCellSx } from '../common/heatTable';
import { Delta } from '../common/values';

const LAG_FIELDS = [
  { field: 'lag0', label: 'same min', help: (leader) => explain(
    `How closely this coin’s price moves matched ${leader}’s moves in the same minute.`,
    `A score near +1 means the coin tended to rise when ${leader} rose and fall when it fell.`) },
  { field: 'lag1', label: '+1 min', help: (leader) => explain(
    `How closely this coin’s moves matched what ${leader} did one minute earlier.`,
    `This compares ${leader}’s move at 10:00 with the coin’s move at 10:01.`) },
  { field: 'later', label: '+2 to 15 min', later: true, help: (leader) => explain(
    `How much of this coin’s answer to ${leader} comes two to fifteen minutes later: the correlations of those fourteen minutes added up. The small number is the minute of the strongest answer.`,
    `0.40 with “+6” under it: the coin keeps answering ${leader}’s moves for several minutes, most strongly six minutes later.`) },
];
const numeric = { fontVariantNumeric: 'tabular-nums' };

/** Volume on a log scale, so the long tail of small coins stays readable next to the majors. */
function VolumeBar({ value, scale }) {
  const share = value > 0 && scale.max > scale.min ? (Math.log10(value) - scale.min) / (scale.max - scale.min) : 0;
  return (
    <Box sx={{ mt: 0.5, ml: 'auto', width: 72, height: 4, bgcolor: 'divider', borderRadius: '0 2px 2px 0' }}>
      <Box sx={{ width: `${Math.max(2, share * 100)}%`, height: '100%', borderRadius: '0 2px 2px 0',
        bgcolor: (theme) => theme.palette.chart.accent }} />
    </Box>
  );
}

/** One correlation of a coin with a leader, as a heat cell. */
function LagCell({ row, leader, field, edges }) {
  const read = row.lag?.leaders[leader];
  if (!read || read[field] === undefined) return <TableCell align="right" sx={{ color: 'text.disabled' }}>–</TableCell>;
  const later = field === 'later';
  return (
    <TableCell align="right" sx={{ '&&': { p: '2px' } }}>
      <Tooltip arrow title={`${row.symbol} vs ${leader}: ${num(read.lag0)} in the same minute, ${num(read.lag1)} one `
        + `minute later, ${num(read.later)} over minutes 2 to ${(read.profile?.length || 16) - 1} (strongest at +${read.peak_lag} min: ${num(read.peak)}) · ISI ${num(read.isi)}`}>
        <Box tabIndex={0} sx={heatCellSx(heatCell(read[field], edges))}>
          {num(read[field])}
          {later && <Box component="span" sx={{ display: 'block', fontSize: 10, opacity: 0.8, lineHeight: 1 }}>+{read.peak_lag} min</Box>}
        </Box>
      </Tooltip>
    </TableCell>
  );
}

function ReactionChip({ row }) {
  if (row.skipped) {
    return <Tooltip arrow title={row.skipped}><Chip size="small" variant="outlined" label="No data" /></Tooltip>;
  }
  if (!row.reaction) return <Box component="span" sx={{ color: 'text.disabled' }}>–</Box>;
  const late = isLate(row);
  return (
    <Tooltip arrow title={row.reaction.help}>
      <Chip size="small" label={row.reaction.label} color={late ? 'warning' : 'default'}
        variant={late ? 'filled' : 'outlined'} />
    </Tooltip>
  );
}

/**
 * Every coin with its liquidity and its reaction to the leaders: filter, sort, tick to select.
 * `leaders` name the lead-lag columns, which stay empty until the scan has a result.
 * `selected` is a list of symbols; `onSelect(symbols, checked)` adds or removes them.
 * `liquidityOnly` leaves out everything about the reaction to the leaders: the table is then
 * the liquidity ranking alone. With `maxHeight` the rows scroll under a fixed header.
 */
function MarketTable({ rows, tiers, leaders = [], scan = null, selected, onSelect, liquidityOnly = false, maxHeight }) {
  const [tier, setTier] = useState('all');
  const [lateOnly, setLateOnly] = useState(false);
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState({ key: 'rank', direction: 'asc' });
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);

  const edges = useMemo(() => xcorrEdgesAbove(scan?.noise_floor), [scan]);
  // a sum of fourteen correlations has a wider noise band than one
  const laterEdges = useMemo(() => xcorrEdgesAbove(scan?.later_floor ?? scan?.noise_floor), [scan]);
  const fields = scan && scan.max_lag ? LAG_FIELDS : LAG_FIELDS.filter((item) => !item.later);
  const volumeScale = useMemo(() => {
    const logs = rows.filter((row) => row.quote_volume_24h > 0).map((row) => Math.log10(row.quote_volume_24h));
    return { min: Math.min(...logs), max: Math.max(...logs) };
  }, [rows]);
  const listed = useMemo(() => sortRows(filterRows(rows, { tier, lateOnly, query }), sort),
    [rows, tier, lateOnly, query, sort]);
  const lateCount = useMemo(() => rows.filter(isLate).length, [rows]);

  useEffect(() => setPage(0), [tier, lateOnly, query, sort]);

  const chosen = new Set(selected);
  const listedChosen = listed.filter((row) => chosen.has(row.symbol)).length;
  const allChosen = listed.length > 0 && listedChosen === listed.length;
  const visible = listed.slice(page * pageSize, (page + 1) * pageSize);

  const columns = [
    { key: 'rank', label: '#', align: 'right', first: 'asc' },
    { key: 'symbol', label: 'Coin', align: 'left', first: 'asc' },
    { label: 'Price', align: 'right' },
    { key: 'change', label: '24h', align: 'right' },
    { key: 'volume', label: '24h volume', align: 'right' },
    { key: 'trades', label: '24h trades', align: 'right' },
    ...leaders.flatMap((leader) => fields.map(({ field, label, help }) => (
      { key: `${leader}:${field}`, group: leader, label, align: 'right', help: help(leader) }))),
    ...(liquidityOnly ? [] : [
      { label: 'Reaction', align: 'left' },
      { key: 'quiet', label: 'Quiet min', align: 'right' },
    ]),
  ];
  const sortBy = (column) => setSort((current) => ({
    key: column.key,
    direction: current.key === column.key ? (current.direction === 'asc' ? 'desc' : 'asc') : column.first || 'desc',
  }));

  return (
    <>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 1.5 }}>
        <ToggleButtonGroup size="small" exclusive value={tier} onChange={(e, value) => value && setTier(value)}
          aria-label="Liquidity tier">
          <ToggleButton value="all" sx={{ textTransform: 'none' }}>All {rows.length}</ToggleButton>
          {Object.entries(TIERS).map(([name, { label, range }]) => (
            <ToggleButton key={name} value={name} title={`${label} liquidity: ${range} by 24h trade count`}
              sx={{ textTransform: 'none' }}>
              {label} {tiers[name]}
            </ToggleButton>
          ))}
          <ToggleButton value="bottom" title={`The ${BOTTOM} least traded coins: the pool the paper picked its small caps from`}
            sx={{ textTransform: 'none' }}>
            Bottom {BOTTOM}
          </ToggleButton>
        </ToggleButtonGroup>
        {!liquidityOnly && (
          <Chip label={`Reacting late${scan ? ` ${lateCount}` : ''}`} disabled={!scan} aria-pressed={lateOnly}
            color={lateOnly ? 'warning' : 'default'} variant={lateOnly ? 'filled' : 'outlined'}
            onClick={() => setLateOnly((on) => !on)} />
        )}
        <TextField size="small" placeholder="Search coin" value={query} onChange={(e) => setQuery(e.target.value)}
          sx={{ ml: 'auto', width: 200 }} inputProps={{ 'aria-label': 'Search coin', name: 'coin-search' }}
          InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
      </Box>

      <TableContainer sx={maxHeight ? { maxHeight } : undefined}>
        <Table size="small" stickyHeader={Boolean(maxHeight)} sx={{ '& .MuiTableCell-root': { whiteSpace: 'nowrap', px: 1 }, '& .MuiTableSortLabel-icon': { fontSize: 16, mx: 0.25 } }}>
          <TableHead>
            <TableRow>
              <TableCell padding="checkbox">
                <Tooltip arrow title={allChosen ? 'Clear these coins' : `Select all ${listed.length} listed coins`}>
                  <Checkbox size="small" checked={allChosen} indeterminate={listedChosen > 0 && !allChosen}
                    disabled={listed.length === 0} inputProps={{ 'aria-label': 'Select all listed coins' }}
                    onChange={() => onSelect(listed.map((row) => row.symbol), !allChosen)} />
                </Tooltip>
              </TableCell>
              {columns.map((column) => {
                const text = column.group ? (
                  <Box component="span" sx={{ lineHeight: 1.25 }}>
                    <Typography variant="caption" color="text.secondary" component="span" display="block">{column.group}</Typography>
                    {column.label}
                  </Box>
                ) : column.label;
                const head = column.key ? (
                  <TableSortLabel active={sort.key === column.key} direction={sort.key === column.key ? sort.direction : column.first || 'desc'}
                    onClick={() => sortBy(column)}>
                    {text}
                  </TableSortLabel>
                ) : text;
                return (
                  <TableCell key={column.key || column.label} align={column.align}
                    sortDirection={sort.key === column.key ? sort.direction : false}>
                    <HelpLabel label={column.group ? `${column.group} ${column.label}` : column.label} help={column.help}>
                      {head}
                    </HelpLabel>
                  </TableCell>
                );
              })}
            </TableRow>
          </TableHead>
          <TableBody>
            {visible.map((row) => {
              const checked = chosen.has(row.symbol);
              return (
                <TableRow key={row.symbol} hover selected={checked} onClick={() => onSelect([row.symbol], !checked)}
                  sx={{ cursor: 'pointer' }}>
                  <TableCell padding="checkbox">
                    <Checkbox size="small" checked={checked} inputProps={{ 'aria-label': `Select ${row.pair}` }}
                      onClick={(e) => e.stopPropagation()} onChange={() => onSelect([row.symbol], !checked)} />
                  </TableCell>
                  <TableCell align="right" sx={{ ...numeric, color: 'text.secondary' }}>{row.rank}</TableCell>
                  <TableCell>
                    <Box component="span" sx={{ fontWeight: 600 }}>{row.symbol}</Box>{' '}
                    <Typography component="span" variant="caption" color="text.secondary">{TIERS[row.tier].label}</Typography>
                  </TableCell>
                  <TableCell align="right" sx={numeric}>{price(row.price)}</TableCell>
                  <TableCell align="right"><Delta value={row.change_pct_24h / 100} digits={2} /></TableCell>
                  <TableCell align="right" sx={numeric}>
                    ${compact(row.quote_volume_24h)}
                    <VolumeBar value={row.quote_volume_24h} scale={volumeScale} />
                  </TableCell>
                  <TableCell align="right" sx={numeric}>{intFmt(row.trades_24h)}</TableCell>
                  {leaders.flatMap((leader) => fields.map(({ field, later }) => (
                    <LagCell key={`${leader}:${field}`} row={row} leader={leader} field={field} edges={later ? laterEdges : edges} />)))}
                  {!liquidityOnly && (
                    <>
                      <TableCell><ReactionChip row={row} /></TableCell>
                      <TableCell align="right" sx={numeric}>{row.lag ? `${num(row.lag.quiet_pct, 0)}%` : '–'}</TableCell>
                    </>
                  )}
                </TableRow>
              );
            })}
            {listed.length === 0 && (
              <TableRow>
                <TableCell colSpan={columns.length + 1} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>
                  No coin matches these filters.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>
      <TablePagination component="div" count={listed.length} page={page} rowsPerPage={pageSize}
        rowsPerPageOptions={[25, 50, 100]} onPageChange={(e, next) => setPage(next)}
        onRowsPerPageChange={(e) => { setPageSize(Number(e.target.value)); setPage(0); }} />

      {scan && (
        <HeatLegend edges={edges} format={(edge) => num(edge)}
          suffix={`· correlations below ${num(scan.noise_floor)} are noise on ${intFmt(scan.bars)} minutes`} />
      )}
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        Coins are ranked by 24-hour trade count, the paper&apos;s measure of liquidity, and cut at its size classes:
        the top {tiers.high}, the next {tiers.mid}, the rest. Volume bars use a log scale.
        {scan && (
          <> Correlations compare each coin&apos;s one-minute return with the leader&apos;s in the same minute and
          with the leader&apos;s one minute earlier (&ldquo;+1 min&rdquo;: the coin answers a minute later), over the {intFmt(scan.bars)} minutes
          up to {utcDateTime(scan.as_of_ms)}.{scan.max_lag ? ` "+2 to ${scan.max_lag} min" adds up the correlations two to ${scan.max_lag} minutes later; below ${num(scan.later_floor)} that sum is noise.` : ''}</>
        )}
      </Typography>
    </>
  );
}

export default MarketTable;
