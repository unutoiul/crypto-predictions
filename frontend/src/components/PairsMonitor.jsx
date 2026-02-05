import { useState, useEffect } from 'react';
import {
  Box,
  Card,
  CardContent,
  Typography,
  Button,
  TextField,
  Chip,
  Grid,
  Alert,
  CircularProgress,
  Container,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import DownloadIcon from '@mui/icons-material/Download';
import DownloadedData from './DownloadedData';

function PairsMonitor({ children, onAddLog }) {
  const [highVolumePairs, setHighVolumePairs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [downloadLoading, setDownloadLoading] = useState(false);
  const [selectedPairs, setSelectedPairs] = useState([]);
  const [interval, setInterval] = useState('1m');
  const [downloadCount, setDownloadCount] = useState(0);
  const today = new Date();
  const lastYear = new Date();
  lastYear.setFullYear(today.getFullYear() - 1);
  const [startDate, setStartDate] = useState(lastYear.toISOString().slice(0, 10));
  const [endDate, setEndDate] = useState(today.toISOString().slice(0, 10));
  const [showAllPairs, setShowAllPairs] = useState(false);

  const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

  const addLog = (message, type = 'info') => {
    if (onAddLog) {
      onAddLog(message, type);
    }
  };

  const fetchHighVolumePairs = async (limit = 20) => {
    setLoading(true);
    addLog(`Fetching top ${limit} volume coins from Binance...`, 'info');
    try {
      const response = await fetch(`${API_BASE}/api/pairs/high-volume?min_volume=1000000&limit=${limit}`);
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }
      const data = await response.json();
      setHighVolumePairs(data.pairs || []);
      addLog('✅ Loaded ' + (data.pairs?.length || 0) + ' coins by volume', 'success');
    } catch (error) {
      console.error('Error fetching high volume pairs:', error);
      setHighVolumePairs([]);
      addLog('❌ Error fetching pairs from Binance: ' + error.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = async () => {
    if (selectedPairs.length === 0) {
      addLog('⚠️ Please select at least one pair', 'error');
      return;
    }
    if (!startDate || !endDate) {
      addLog('⚠️ Please select date range', 'error');
      return;
    }
    setDownloadLoading(true);
    addLog('📥 Starting download for ' + selectedPairs.length + ' pairs (' + interval + ' timeframe)...', 'info');
    try {
      const results = [];
      for (const symbol of selectedPairs) {
        addLog('Downloading ' + symbol + '/USDT (' + startDate + ' to ' + endDate + ')...', 'info');
        const response = await fetch(
          API_BASE + '/api/data/download/' + symbol + 
          '?interval=' + interval + 
          '&start_date=' + startDate +
          '&end_date=' + endDate
        );
        const data = await response.json();
        results.push({ symbol: data.symbol, count: data.count, interval: data.interval });
        addLog('✅ ' + symbol + ': ' + data.count + ' candles (' + data.start_date + ' to ' + data.end_date + ')', 'success');
      }
      addLog('🎉 All downloads completed! Total: ' + results.length + ' pairs', 'success');
      setDownloadCount(prev => prev + 1);
    } catch (error) {
      console.error('Error downloading data:', error);
      addLog('❌ Error downloading data: ' + error.message, 'error');
    } finally {
      setDownloadLoading(false);
    }
  };

  const togglePairSelection = (symbol) => {
    setSelectedPairs(prev => prev.includes(symbol) ? prev.filter(s => s !== symbol) : [...prev, symbol]);
  };

  const clearSelection = () => {
    setSelectedPairs([]);
    addLog('Cleared selection', 'info');
  };

  useEffect(() => {
    fetchHighVolumePairs(showAllPairs ? 100 : 20);
    addLog('PairsMonitor initialized', 'info');
  }, []);

  useEffect(() => {
    fetchHighVolumePairs(showAllPairs ? 100 : 20);
  }, [showAllPairs]);

  return (
    <Container maxWidth="xl">
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>📥 Data Download</Typography>
        <Typography variant="body2" color="text.secondary">Download historical data from Binance for training models.</Typography>
      </Box>
      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
            <Typography variant="h6" component="div">📊 High Volume Pairs</Typography>
            <Button variant="outlined" startIcon={<RefreshIcon />} onClick={fetchHighVolumePairs} disabled={loading}>Refresh</Button>
          </Box>
          <Card sx={{ mb: 3 }}>
            <CardContent>
              {loading ? (
                <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}><CircularProgress /></Box>
              ) : highVolumePairs.length === 0 ? (
                <Alert severity="warning" sx={{ mt: 2 }}>
                  No coins loaded. Make sure the backend is running on {API_BASE}
                </Alert>
              ) : (
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
                  {highVolumePairs.slice(0, showAllPairs ? 100 : 12).map((pair) => (
                    <Chip
                      key={pair.symbol}
                      size="small"
                      label={
                        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', py: 0.5 }}>
                          <Typography variant="body2" fontWeight="bold">{pair.symbol}/USDT</Typography>
                          <Typography variant="caption" color="text.secondary">${pair.price?.toFixed(2)} ({pair.price_change_percent_24h > 0 ? '+' : ''}{pair.price_change_percent_24h?.toFixed(2)}%)</Typography>
                        </Box>
                      }
                      onClick={() => { togglePairSelection(pair.symbol); addLog((selectedPairs.includes(pair.symbol) ? 'Deselected' : 'Selected') + ' ' + pair.symbol + '/USDT', 'info'); }}
                      variant={selectedPairs.includes(pair.symbol) ? 'filled' : 'outlined'}
                      sx={{
                        cursor: 'pointer',
                        height: 'auto',
                        py: 0.5,
                        px: 1,
                        '& .MuiChip-label': { px: 0.25 },
                        '&:hover': { transform: 'translateY(-1px)', transition: 'transform 0.15s', boxShadow: 1 },
                      }}
                    />
                  ))}
                </Box>
              )}
              {highVolumePairs.length > 12 && (
                <Box sx={{ display: 'flex', justifyContent: 'center', mt: 2 }}>
                  <Button
                    variant="text"
                    size="small"
                    onClick={() => setShowAllPairs(prev => !prev)}
                  >
                    {showAllPairs ? 'Show less' : 'Show more'}
                  </Button>
                </Box>
              )}
              {selectedPairs.length > 0 && (
                <Alert severity="info" sx={{ mt: 2 }}>Selected {selectedPairs.length} coin{selectedPairs.length > 1 ? 's' : ''}: {selectedPairs.join(', ')}</Alert>
              )}
            </CardContent>
          </Card>
          <Card sx={{ mb: 3 }}>
            <CardContent>
              <Grid container spacing={2} sx={{ mb: 2 }}>
                <Grid item xs={12} sm={3}>
                  <TextField fullWidth size="small" type="date" label="Start Date" value={startDate || ''} onChange={(e) => { setStartDate(e.target.value); addLog('Start date set to ' + e.target.value, 'info'); }} InputLabelProps={{ shrink: true }} />
                </Grid>
                <Grid item xs={12} sm={3}>
                  <TextField fullWidth size="small" type="date" label="End Date" value={endDate || ''} onChange={(e) => { setEndDate(e.target.value); addLog('End date set to ' + e.target.value, 'info'); }} InputLabelProps={{ shrink: true }} />
                </Grid>
                <Grid item xs={12} sm={6} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Typography variant="subtitle2" sx={{ minWidth: '80px' }}>Timeframe:</Typography>
                  <Box sx={{ display: 'flex', gap: 1 }}>
                    {['1m', '5m', '15m'].map((tf) => (
                      <Chip key={tf} label={tf} onClick={() => { setInterval(tf); addLog('Timeframe set to ' + tf, 'info'); }} variant={interval === tf ? 'filled' : 'outlined'} sx={{ cursor: 'pointer', minWidth: '60px', '&:hover': { transform: 'scale(1.05)', transition: 'transform 0.2s' } }} />
                    ))}
                  </Box>
                </Grid>
              </Grid>
              <Button fullWidth variant="contained" color="primary" size="large" startIcon={downloadLoading ? <CircularProgress size={20} /> : <DownloadIcon />} onClick={handleDownload} disabled={downloadLoading || selectedPairs.length === 0}>{downloadLoading ? 'Downloading...' : 'Download Data'}</Button>
            </CardContent>
          </Card>
          {children && (
            <Box sx={{ mb: 3 }}>
              {children}
            </Box>
          )}
        </CardContent>
      </Card>
      
      {/* Downloaded Data Files */}
      <DownloadedData onAddLog={addLog} refreshTrigger={downloadCount} />
      
      <Alert severity="info" sx={{ mt: 2 }}>
        <Typography variant="body2"><strong>Tip:</strong> After downloading data, go to the Training Monitor tab to train models.</Typography>
      </Alert>
    </Container>
  );
}

export default PairsMonitor;
