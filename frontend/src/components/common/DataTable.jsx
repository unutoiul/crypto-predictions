import { Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from '@mui/material';
import HelpLabel from './HelpLabel';

/**
 * Compact table. `columns` are labels, or { label, align, help }: by default the first column is
 * left-aligned and the others (numbers) right-aligned. Falsy entries are skipped.
 * `children` are the body rows. With `maxHeight` the table scrolls under a fixed header.
 */
function DataTable({ columns, children, maxHeight, nowrap = true }) {
  const heads = columns
    .filter(Boolean)
    .map((column, i) => (typeof column === 'string' ? { label: column, align: i === 0 ? 'left' : 'right' } : column));
  return (
    <TableContainer sx={maxHeight ? { maxHeight } : undefined}>
      <Table size="small" stickyHeader={Boolean(maxHeight)} sx={nowrap ? { '& td': { whiteSpace: 'nowrap' } } : undefined}>
        <TableHead>
          <TableRow>
            {heads.map((head) => (
              <TableCell key={head.label} align={head.align || 'left'}>
                <HelpLabel label={head.label} help={head.help} />
              </TableCell>
            ))}
          </TableRow>
        </TableHead>
        <TableBody>{children}</TableBody>
      </Table>
    </TableContainer>
  );
}

export default DataTable;
