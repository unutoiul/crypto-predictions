import { Box, Chip, Grid, Paper, Typography } from '@mui/material';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import SectionCard from '../common/SectionCard';

/** One tile per saved model. models: [{ coin, accuracy, type }]. */
function TrainedModels({ models }) {
  return (
    <SectionCard title={`Trained Models (${models.length})`} sx={{ mb: 0 }}>
      <Grid container spacing={2}>
        {models.map((model) => (
          <Grid item xs={12} sm={6} md={4} key={model.coin}>
            <Paper variant="outlined" sx={{ p: 2 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                <Typography variant="subtitle1" fontWeight="bold">{model.coin}</Typography>
                <CheckCircleIcon color="success" />
              </Box>
              <Typography variant="body2" color="text.secondary">
                Accuracy: <strong>{model.accuracy ? `${(model.accuracy * 100).toFixed(1)}%` : 'N/A'}</strong>
              </Typography>
              {model.type && <Chip label={model.type} size="small" sx={{ mt: 1 }} />}
            </Paper>
          </Grid>
        ))}
      </Grid>
    </SectionCard>
  );
}

export default TrainedModels;
