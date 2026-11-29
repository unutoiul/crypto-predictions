import { Box, Tooltip } from '@mui/material';
import { heatCell } from '../../theme/heat';
import { HeatLegend, headCellSx, heatCellSx, heatTableStyle } from './heatTable';

/**
 * A table whose cells are coloured by their value.
 * rows: [{ key, label, values }] with one value per column.
 * A cell's colour comes from `(value - zero) / scale` against `edges`; without `scale` the
 * largest absolute value in the grid is used, so cells show their share of it.
 */
function HeatGrid({ corner = '', columns, rows, format, edges, scale, zero = 0, legend }) {
  const all = rows.flatMap((row) => row.values).filter((v) => v !== null && v !== undefined && Number.isFinite(v));
  const unit = scale || Math.max(0, ...all.map((v) => Math.abs(v - zero)));
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <table style={heatTableStyle}>
        <thead>
          <tr>
            <Box component="th" sx={{ ...headCellSx, textAlign: 'left' }}>{corner}</Box>
            {columns.map((column) => (
              // long headings wrap instead of stretching the grid
              <Box component="th" key={column} sx={{ ...headCellSx, maxWidth: 124, verticalAlign: 'bottom', lineHeight: 1.25 }}>
                {column}
              </Box>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key || row.label}>
              <Box component="th" sx={{ ...headCellSx, textAlign: 'left', minWidth: 140, maxWidth: 210, lineHeight: 1.25, color: 'text.primary' }}>
                {row.label}
              </Box>
              {row.values.map((value, i) => {
                const known = value !== null && value !== undefined && Number.isFinite(value);
                return (
                  <Tooltip key={columns[i]} title={`${row.label}, ${columns[i]}: ${known ? format(value) : 'no value'}`} arrow>
                    <Box component="td" tabIndex={0} sx={heatCellSx(heatCell(known ? value - zero : null, edges, unit), false)}>
                      {known ? format(value) : '–'}
                    </Box>
                  </Tooltip>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {legend && <HeatLegend edges={edges} {...legend} />}
    </Box>
  );
}

export default HeatGrid;
