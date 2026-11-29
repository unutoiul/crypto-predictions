/** Pieces shared by the single-regime and walk-forward result views. */
import { Alert, Box, Grid, Typography } from '@mui/material';
import { STATUS } from '../../utils/status';
import { StatTile } from '../common/values';

/** The plain-language assessment of a result. */
export function Verdict({ assessment }) {
  if (!assessment) return null;
  const status = STATUS[assessment.status] || { severity: 'info' };
  return (
    <Alert severity={status.severity} sx={{ mb: 2 }}>
      <Typography variant="subtitle2">{assessment.headline}</Typography>
      <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5 }}>
        {assessment.points.map((point, index) => (
          <Typography component="li" variant="body2" key={index}>{point.text}</Typography>
        ))}
      </Box>
    </Alert>
  );
}

/** A row of headline numbers. tiles: [{ label, value, note }]. */
export function TileRow({ tiles }) {
  return (
    <Grid container spacing={1.5}>
      {tiles.map((tile) => (
        <Grid item xs={6} md={4} lg={12 / Math.min(tiles.length, 6)} key={tile.label}><StatTile {...tile} /></Grid>
      ))}
    </Grid>
  );
}
