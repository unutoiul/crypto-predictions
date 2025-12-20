import { useState, useEffect } from 'react';
import { Box, Container, Card, CardContent, Typography, LinearProgress, Grid, Alert } from '@mui/material';
import ManualControls from './ManualControls';
import TrainingProgress from './TrainingProgress';
import ModelChart from './ModelChart';
import PatternsList from './PatternsList';
import TrainedModels from './TrainedModels';
import TrainingLog from './TrainingLog';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';

function TrainingMonitor() {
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

  // UI state for data download / training parameters
  const [startDate, setStartDate] = useState(null);
  const [endDate, setEndDate] = useState(null);
  const [selectedCoins, setSelectedCoins] = useState(['DOGE']);
  const [coinOptions, setCoinOptions] = useState([]);
  const [intervalMinutes, setIntervalMinutes] = useState(1);
  const [downloadStatus, setDownloadStatus] = useState('');
  const [trainStatus, setTrainStatus] = useState('');

  // Fetch available coin symbols from backend
  useEffect(() => {
    const fetchCoins = async () => {
      try {
        const res = await fetch('http://localhost:8000/api/coins');
        const data = await res.json();
        setCoinOptions(data.coins || []);
      } catch (e) {
        console.error('Failed to fetch coin options', e);
      }
    };
    fetchCoins();
  }, []);

  // Handler to download historical data for the selected coins and range
  const handleDownload = async () => {
    if (!startDate || !endDate) {
      setDownloadStatus('Please select both start and end dates.');
      return;
    }
    if (selectedCoins.length === 0) {
      setDownloadStatus('Select at least one coin.');
      return;
    }
    try {
      setDownloadStatus('Downloading...');
      const results = [];
      const intervalStr = `${intervalMinutes}m`;
      for (const coin of selectedCoins) {
        const response = await fetch(`http://localhost:8000/api/chart/${coin}?limit=2000&interval=${intervalStr}`);
        const data = await response.json();
        results.push({ coin, count: data.candles?.length || 0 });
      }
      const summary = results.map(r => `${r.coin}: ${r.count} candles`).join(' | ');
      setDownloadStatus(`Downloaded: ${summary}`);
    } catch (e) {
      console.error(e);
      setDownloadStatus('Error downloading data.');
    }
  };

  // Handler to trigger manual training for the selected coin against BTC
  const handleTrain = async () => {
    try {
      setTrainStatus('Training started...');
      const payload = {
        base: 'BTC',
        target: selectedCoins[0] || null,
        start: startDate ? startDate.toISOString() : null,
        end: endDate ? endDate.toISOString() : null,
        interval: `${intervalMinutes}m`,
      };
      const res = await fetch('http://localhost:8000/api/train', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const result = await res.json();
      setTrainStatus(`Training completed. Accuracy: ${result.accuracy || 'N/A'}`);
    } catch (e) {
      console.error(e);
      setTrainStatus('Training failed.');
    }
  };

  // Chart options (passed to ModelChart)
  const accuracyChartOptions = {
    chart: { type: 'line', backgroundColor: '#1a2332', height: 300 },
    title: { text: 'Model Training Accuracy', style: { color: '#fff' } },
    xAxis: { categories: trainingStatus.completedCoins, labels: { style: { color: '#888' } } },
    yAxis: { title: { text: 'Accuracy %', style: { color: '#fff' } }, labels: { style: { color: '#888' } }, min: 0, max: 100 },
    series: [
      { name: 'Direction Accuracy', data: trainingStatus.models.map(m => m.direction_accuracy * 100), color: '#4caf50' },
      { name: 'Fake Breakout F1', data: trainingStatus.models.map(m => m.fake_breakout_f1 * 100), color: '#ff9800' },
    ],
    credits: { enabled: false },
    legend: { itemStyle: { color: '#fff' } },
  };

  return (
    <Container maxWidth="xl" sx={{ mt: 4, mb: 4 }}>
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4" gutterBottom>🎓 Model Training Monitor</Typography>
        <Typography variant="body1" color="text.secondary">Manual data download and training controls.</Typography>
      </Box>

      <ManualControls
        startDate={startDate}
        setStartDate={setStartDate}
        endDate={endDate}
        setEndDate={setEndDate}
        selectedCoins={selectedCoins}
        setSelectedCoins={setSelectedCoins}
        coinOptions={coinOptions}
        intervalMinutes={intervalMinutes}
        setIntervalMinutes={setIntervalMinutes}
        handleDownload={handleDownload}
        handleTrain={handleTrain}
        downloadStatus={downloadStatus}
        trainStatus={trainStatus}
      />

      <TrainingProgress trainingStatus={trainingStatus} />

      <Grid container spacing={3}>
        <Grid item xs={12} md={8}>
          <ModelChart options={accuracyChartOptions} />
        </Grid>
        <Grid item xs={12} md={4}>
          <PatternsList patterns={trainingStatus.patterns} />
        </Grid>
      </Grid>

      <Grid container spacing={3} sx={{ mt: 2 }}>
        <Grid item xs={12} md={8}>
          <TrainedModels models={trainingStatus.models} />
        </Grid>
        <Grid item xs={12} md={4}>
          <TrainingLog logs={trainingStatus.logs} />
        </Grid>
      </Grid>

      <Alert severity="info" sx={{ mt: 3 }}>
        <Typography variant="body2"><strong>Note:</strong> This section now lets you manually download historical data and trigger training for a selected coin against BTC.</Typography>
      </Alert>
    </Container>
  );
}

export default TrainingMonitor;
