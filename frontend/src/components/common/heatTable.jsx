/** Cell styles and legend shared by the heat tables. */
import { Box, Typography } from '@mui/material';
import { heatLegendSteps } from '../../theme/heat';

export const heatTableStyle = { borderCollapse: 'separate', borderSpacing: 2 };

export const headCellSx = { px: 1, py: 0.5, fontSize: 12, fontWeight: 500, color: 'text.secondary', textAlign: 'right' };

/** `highlighted` outlines the cell the reader should notice. */
export const heatCellSx = (colorPair, highlighted) => ({
  px: '10px',
  py: '7px',
  textAlign: 'right',
  borderRadius: '3px',
  fontSize: 13,
  fontVariantNumeric: 'tabular-nums',
  minWidth: 62,
  bgcolor: colorPair.background,
  color: colorPair.color,
  fontWeight: highlighted ? 600 : 400,
  outline: highlighted ? '2px solid' : 'none',
  outlineColor: 'text.primary',
  outlineOffset: -2,
});

export function HeatLegend({ edges, format, suffix, negativeLabel }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, mt: 1 }}>
      {heatLegendSteps(edges, format, negativeLabel).map((step) => (
        <Box key={step.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
          <Box sx={{ width: 14, height: 14, borderRadius: '2px', bgcolor: step.background }} />
          <Typography variant="caption" color="text.secondary">
            {step.label}
          </Typography>
        </Box>
      ))}
      {suffix && (
        <Typography variant="caption" color="text.secondary">
          {suffix}
        </Typography>
      )}
    </Box>
  );
}
