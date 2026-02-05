import { useState, useEffect } from 'react';
import { Box, Container, Card, CardContent, Typography, LinearProgress, Grid, Alert } from '@mui/material';
import TrainingProgress from './TrainingProgress';
import ModelChart from './ModelChart';
import PatternsList from './PatternsList';
import TrainedModels from './TrainedModels';
import TrainingLog from './TrainingLog';
import DownloadedData from './DownloadedData';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';

function TrainingMonitor({ onAddLog }) {
  const [trainingStatus, setTrainingStatus] = useState({
    phase: 'Connecting...',
    progress: 0,
    currentCoin: null,
    completedCoins: [],
    models: [],
    patterns: [],
    totalCoins: 20,
    logs: [],
  });


  // Chart options (passed to ModelChart)
  const accuracyChartOptions = {
    chart: { type: 'line', backgroundColor: '#ffffff', height: 300 },
    title: { text: 'Model Training Accuracy', style: { color: '#212121', fontWeight: '600' } },
    xAxis: { 
      categories: trainingStatus.completedCoins, 
      labels: { style: { color: '#616161' } },
      gridLineColor: '#e0e0e0',
    },
    yAxis: { 
      title: { text: 'Accuracy %', style: { color: '#424242' } }, 
      labels: { style: { color: '#616161' } }, 
      min: 0, 
      max: 100,
      gridLineColor: '#e0e0e0',
    },
    series: [
      { name: 'Direction Accuracy', data: trainingStatus.models.map(m => m.direction_accuracy * 100), color: '#2e7d32' },
      { name: 'Fake Breakout F1', data: trainingStatus.models.map(m => m.fake_breakout_f1 * 100), color: '#ed6c02' },
    ],
    credits: { enabled: false },
    legend: { itemStyle: { color: '#424242' } },
  };

  return (
    <Container maxWidth="xl" >
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>🎓 Model Training Monitor</Typography>
        <Typography variant="body2" color="text.secondary">Train models using downloaded historical data.</Typography>
      </Box>

      {/* Downloaded Data Files */}
      <DownloadedData onAddLog={onAddLog} />

      <TrainingProgress trainingStatus={trainingStatus} />

      <Grid container spacing={2}>
        <Grid item xs={12} md={8}>
          <ModelChart options={accuracyChartOptions} />
        </Grid>
        <Grid item xs={12} md={4}>
          <PatternsList patterns={trainingStatus.patterns} />
        </Grid>
      </Grid>

      <Grid container spacing={2} sx={{ mt: 1 }}>
        <Grid item xs={12} md={7}>
          <TrainedModels models={trainingStatus.models} />
        </Grid>
        <Grid item xs={12} md={5}>
          <TrainingLog logs={trainingStatus.logs} />
        </Grid>
      </Grid>

      <Alert severity="info" sx={{ mt: 2 }}>
        <Typography variant="body2"><strong>Note:</strong> Download historical data from the Data Download tab first, then use this section to train models.</Typography>
      </Alert>
    </Container>
  );
}

export default TrainingMonitor;
