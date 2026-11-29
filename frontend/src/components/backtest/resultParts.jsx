/** Pieces shared by the single-regime and walk-forward result views. */
import { Alert, Box, Typography } from '@mui/material';
import { STATUS } from '../../utils/status';

export function SectionTitle({ title, note }) {
  return (
    <Box sx={{ mt: 3, mb: 1 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>{title}</Typography>
      {note && <Typography variant="body2" color="text.secondary">{note}</Typography>}
    </Box>
  );
}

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
