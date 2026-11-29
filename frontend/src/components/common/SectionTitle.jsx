import { Box, Typography } from '@mui/material';

/** Heading of one chart or table inside a card, with an optional line saying how to read it. */
function SectionTitle({ title, note }) {
  return (
    <Box sx={{ mt: 3, mb: 1 }}>
      <Typography variant="subtitle1" component="h3" sx={{ fontWeight: 600 }}>{title}</Typography>
      {note && <Typography variant="body2" color="text.secondary">{note}</Typography>}
    </Box>
  );
}

export default SectionTitle;
