import { Box, Typography } from '@mui/material';
import HelpLabel from './HelpLabel';

/** Title and one-paragraph purpose of a page. */
function PageHeader({ title, children }) {
  return (
    <Box sx={{ mb: 2 }}>
      <Typography variant="h5" component="h1" gutterBottom><HelpLabel label={title} /></Typography>
      <Typography variant="body2" color="text.secondary">{children}</Typography>
    </Box>
  );
}

export default PageHeader;
