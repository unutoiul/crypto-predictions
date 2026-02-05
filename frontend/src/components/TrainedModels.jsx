import { Card, CardContent, Typography, Chip, Box, Grid } from '@mui/material';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';

function TrainedModels({ models }) {
  if (!models || models.length === 0) {
    return (
      <Card elevation={3}>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            Trained Models
          </Typography>
          <Typography color="text.secondary">
            No models trained yet. Start training to see models here.
          </Typography>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card elevation={3}>
      <CardContent>
        <Typography variant="h6" gutterBottom>
          Trained Models ({models.length})
        </Typography>
        <Grid container spacing={2}>
          {models.map((model, index) => (
            <Grid item xs={12} sm={6} md={4} key={index}>
              <Card variant="outlined">
                <CardContent>
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                    <Typography variant="subtitle1" fontWeight="bold">
                      {model.coin}
                    </Typography>
                    <CheckCircleIcon color="success" />
                  </Box>
                  <Typography variant="body2" color="text.secondary">
                    Accuracy: <strong>{model.accuracy ? `${(model.accuracy * 100).toFixed(1)}%` : 'N/A'}</strong>
                  </Typography>
                  {model.type && (
                    <Chip label={model.type} size="small" sx={{ mt: 1 }} />
                  )}
                </CardContent>
              </Card>
            </Grid>
          ))}
        </Grid>
      </CardContent>
    </Card>
  );
}

export default TrainedModels;
