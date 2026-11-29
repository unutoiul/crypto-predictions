/** Small pieces that display one value. */
import { Box, Paper, Typography } from '@mui/material';
import { pct, signColor } from '../../utils/format';
import HelpLabel from './HelpLabel';

/** Signed percentage in the theme's up / down colour. */
export function Delta({ value, digits = 1 }) {
  return (
    <Box component="span" sx={{ color: signColor(value), fontVariantNumeric: 'tabular-nums' }}>
      {pct(value, digits)}
    </Box>
  );
}

/** One headline number. */
export function StatTile({ label, value, note }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, height: '100%' }}>
      <Typography variant="caption" color="text.secondary" component="div">
        <HelpLabel label={label} />
      </Typography>
      <Typography sx={{ fontSize: 22, fontWeight: 600, lineHeight: 1.3 }}>{value}</Typography>
      {note && (
        <Typography variant="caption" color="text.secondary" component="div">
          {note}
        </Typography>
      )}
    </Paper>
  );
}

/** Colour key shown next to a coin name in tables. */
export function Swatch({ color }) {
  return (
    <Box
      component="span"
      sx={{ display: 'inline-block', width: 14, height: 3, borderRadius: 1, bgcolor: color, mr: 1, verticalAlign: 'middle' }}
    />
  );
}
