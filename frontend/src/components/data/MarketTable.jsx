import { useEffect, useMemo, useState } from 'react';
import {
  Box,
  Checkbox,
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
import { compact, intFmt, price } from '../../utils/format';
import { BOTTOM, TIERS, filterRows, sortRows } from '../../utils/market';
import HelpLabel from '../common/HelpLabel';
import { Delta } from '../common/values';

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

const COLUMNS = [
  { key: 'rank', label: '#', align: 'right', first: 'asc' },
  { key: 'symbol', label: 'Coin', align: 'left', first: 'asc' },
  { key: 'price', label: 'Price', align: 'right' },
  { key: 'change', label: '24h', align: 'right' },
  { key: 'volume', label: '24h volume', align: 'right' },
  { key: 'trades', label: '24h trades', align: 'right' },
];

/**
 * Every coin trading on Binance with its liquidity: filter, sort, tick to select.
 * `selected` is a list of symbols; `onSelect(symbols, checked)` adds or removes them.
 * With `maxHeight` the rows scroll under a fixed header.
 */
function MarketTable({ rows, tiers, selected, onSelect, maxHeight }) {
  const [tier, setTier] = useState('all');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState({ key: 'rank', direction: 'asc' });
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);

  const volumeScale = useMemo(() => {
    const logs = rows.filter((row) => row.quote_volume_24h > 0).map((row) => Math.log10(row.quote_volume_24h));
    return { min: Math.min(...logs), max: Math.max(...logs) };
  }, [rows]);
  const listed = useMemo(() => sortRows(filterRows(rows, { tier, query }), sort), [rows, tier, query, sort]);

  useEffect(() => setPage(0), [tier, query, sort]);

  const chosen = new Set(selected);
  const listedChosen = listed.filter((row) => chosen.has(row.symbol)).length;
  const allChosen = listed.length > 0 && listedChosen === listed.length;
  const visible = listed.slice(page * pageSize, (page + 1) * pageSize);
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
          <ToggleButton value="bottom" title={`The ${BOTTOM} least traded coins`} sx={{ textTransform: 'none' }}>
            Bottom {BOTTOM}
          </ToggleButton>
        </ToggleButtonGroup>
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
              {COLUMNS.map((column) => (
                <TableCell key={column.key} align={column.align} sortDirection={sort.key === column.key ? sort.direction : false}>
                  <HelpLabel label={column.label}>
                    <TableSortLabel active={sort.key === column.key}
                      direction={sort.key === column.key ? sort.direction : column.first || 'desc'} onClick={() => sortBy(column)}>
                      {column.label}
                    </TableSortLabel>
                  </HelpLabel>
                </TableCell>
              ))}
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
                </TableRow>
              );
            })}
            {listed.length === 0 && (
              <TableRow>
                <TableCell colSpan={COLUMNS.length + 1} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>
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
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        Coins are ranked by 24-hour trade count and cut into liquidity tiers: the top {tiers.high}, the next {tiers.mid},
        the rest. Volume bars use a log scale.
      </Typography>
    </>
  );
}

export default MarketTable;
