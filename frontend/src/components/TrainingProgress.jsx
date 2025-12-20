import React from 'react';
import { Card, CardContent, Typography, LinearProgress, Box, Grid, Chip } from '@mui/material';
import HourglassEmptyIcon from '@mui/icons-material/HourglassEmpty';

function TrainingProgress({ trainingStatus }) {
  return (
    <Card elevation={3} sx={{ mb: 3 }}>
      <CardContent>
        <Typography variant="h6" gutterBottom>Training Progress</Typography>
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
          <Box sx={{ flexGrow: 1, mr: 2 }}>
            <LinearProgress variant="determinate" value={trainingStatus.progress} sx={{ height: 10, borderRadius: 5 }} />
          </Box>
          <Typography variant="body2" color="text.secondary">{trainingStatus.progress}%</Typography>
        </Box>
        <Grid container spacing={2}>
          <Grid item xs={12} md={3}>
            <Typography variant="body2" color="text.secondary">Current Phase</Typography>
            <Chip label={trainingStatus.phase} color="primary" size="small" icon={<HourglassEmptyIcon />} />
          </Grid>
          <Grid item xs={12} md={3}>
            <Typography variant="body2" color="text.secondary">Current Coin</Typography>
            <Typography variant="h6">{trainingStatus.currentCoin || 'N/A'}</Typography>
          </Grid>
          <Grid item xs={12} md={3}>
            <Typography variant="body2" color="text.secondary">Completed</Typography>
            <Typography variant="h6">{trainingStatus.completedCoins.length} / {trainingStatus.totalCoins}</Typography>
          </Grid>
          <Grid item xs={12} md={3}>
            <Typography variant="body2" color="text.secondary">Patterns Found</Typography>
            <Typography variant="h6">{trainingStatus.patterns.length}</Typography>
          </Grid>
        </Grid>
      </CardContent>
    </Card>
  );
}

export default TrainingProgress;
