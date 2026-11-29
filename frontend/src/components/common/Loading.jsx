import { Box, CircularProgress } from '@mui/material';

/** Centred spinner for a section that is still loading. */
function Loading({ size, py = 3 }) {
  return (
    <Box sx={{ display: 'flex', justifyContent: 'center', py }}>
      <CircularProgress size={size} />
    </Box>
  );
}

export default Loading;
