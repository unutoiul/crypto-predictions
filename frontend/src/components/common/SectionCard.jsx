import { Box, Card, CardContent, Typography } from '@mui/material';

/** A card with an optional heading, explanation and buttons on the right. */
function SectionCard({ title, subtitle, actions, children, sx }) {
  return (
    <Card sx={{ mb: 3, ...sx }}>
      <CardContent>
        {(title || actions) && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 2, mb: 1.5 }}>
            <Box sx={{ flex: '1 1 320px' }}>
              <Typography variant="h6" component="h2">{title}</Typography>
              {subtitle && <Typography variant="body2" color="text.secondary">{subtitle}</Typography>}
            </Box>
            {actions && <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>{actions}</Box>}
          </Box>
        )}
        {children}
      </CardContent>
    </Card>
  );
}

export default SectionCard;
