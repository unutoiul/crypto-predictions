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
import ResearchDatasets from './ResearchDatasets';

function PairsMonitor({ children, onAddLog }) {
  const [highVolumePairs, setHighVolumePairs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [downloadLoading, setDownloadLoading] = useState(false);
  const [selectedPairs, setSelectedPairs] = useState([]);
  const [interval, setInterval] = useState('1m');
  const [downloadCount, setDownloadCount] = useState(0);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  const [startDate, setStartDate] = useState(yesterday.toISOString().slice(0, 10));
  const [endDate, setEndDate] = useState(today.toISOString().slice(0, 10));
  const [showAllPairs, setShowAllPairs] = useState(false);

  const API_BASE = import.meta.env.VITE_API_URL;

  const addLog = (message, type = 'info') => {
    if (onAddLog) {
      onAddLog(message, type);
    }
  };

  const downloadWithStream = (symbol) => new Promise((resolve, reject) => {
    const params = new URLSearchParams({
      interval,
      start_date: startDate,
      end_date: endDate
    });
    const url = `${API_BASE}/api/data/download/stream/${symbol}?${params.toString()}`;
    const source = new EventSource(url);

    source.addEventListener('log', (event) => {
      try {
        const payload = JSON.parse(event.data);
        addLog(payload.message, payload.type);
      } catch (e) {
        addLog(event.data, 'info');
      }
    });

    source.addEventListener('done', (event) => {
      try {
        const payload = JSON.parse(event.data);
        source.close();
        resolve(payload);
      } catch (e) {
        source.close();
        reject(new Error('Failed to parse completion response'));
      }
    });

    source.addEventListener('failed', (event) => {
      try {
        const payload = JSON.parse(event.data);
        source.close();
        reject(new Error(payload.message || 'Download failed'));
      } catch (e) {
        source.close();
        reject(new Error('Download failed'));
      }
    });

    source.onerror = () => {
      source.close();
      reject(new Error('Connection lost while streaming download logs'));
    };
  });

  const intervalMinutesMap = {
    '1m': 1,
    '5m': 5,
    '15m': 15,
  };

  const getIntervalMinutes = (tf) => intervalMinutesMap[tf];

  const estimateCandles = (start, end, tf) => {
    if (!start || !end) {
      return 0;
    }
    const startMs = new Date(start + 'T00:00:00Z').getTime();
    const endMs = new Date(end + 'T23:59:59Z').getTime();
    if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) {
      return 0;
    }
    const intervalMs = getIntervalMinutes(tf) * 60 * 1000;
    return Math.max(1, Math.floor((endMs - startMs) / intervalMs) + 1);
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
      setHighVolumePairs(data.pairs);
      addLog('✅ Loaded ' + data.pairs.length + ' coins by volume', 'success');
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
    const estimatedPerPair = estimateCandles(startDate, endDate, interval);
    const estimatedTotal = estimatedPerPair * selectedPairs.length;
    addLog('📥 Starting download for ' + selectedPairs.length + ' pairs (' + interval + ' timeframe)...', 'info');
    if (estimatedPerPair > 0) {
      addLog(`📊 Estimated candles per pair: ~${estimatedPerPair.toLocaleString()} (total ~${estimatedTotal.toLocaleString()})`, 'info');
    }
    try {
      const results = [];
      for (let index = 0; index < selectedPairs.length; index += 1) {
        const symbol = selectedPairs[index];
        const progress = `${index + 1}/${selectedPairs.length}`;
        const remainingPairs = selectedPairs.length - (index + 1);
        const remainingEstimated = estimatedPerPair > 0 ? estimatedPerPair * remainingPairs : null;
        addLog(`⏳ (${progress}) Downloading ${symbol}/USDT (${startDate} to ${endDate})...`, 'info');
        let data;
        try {
          data = await downloadWithStream(symbol);
        } catch (error) {
          throw new Error(`Failed for ${symbol}: ${error.message}`);
        }
        const count = data.count;
        const startLabel = data.start_date;
        const endLabel = data.end_date;
        results.push({ symbol: data.symbol, count, interval: data.interval });
        const perPairRemaining = estimatedPerPair > 0 ? Math.max(estimatedPerPair - count, 0) : null;
        const remainingLabel = remainingEstimated !== null ? ` | est remaining all pairs: ~${remainingEstimated.toLocaleString()}` : '';
        const perPairLabel = perPairRemaining !== null ? ` | est remaining for ${symbol}: ~${perPairRemaining.toLocaleString()}` : '';
        addLog(`✅ (${progress}) ${symbol}: ${count} candles (${startLabel} to ${endLabel})${perPairLabel}${remainingLabel}`, count > 0 ? 'success' : 'warning');
        if (data.saved_to) {
          addLog(`💾 Saved to ${data.saved_to}`, 'info');
        }
        if (typeof data.saved_to_exists === 'boolean') {
          addLog(`📄 File exists on server: ${data.saved_to_exists ? 'yes' : 'no'}`, data.saved_to_exists ? 'success' : 'warning');
        }
        if (data.data_dir) {
          addLog(`📂 Server data dir: ${data.data_dir}`, 'info');
        }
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

  useEffect(() => {
    const limit = showAllPairs ? 100 : 20;
    fetchHighVolumePairs(limit);
  }, [showAllPairs]);

  return (
    <Container maxWidth="xl">
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>📥 Data Download</Typography>
        <Typography variant="body2" color="text.secondary">Download historical data from Binance for training models.</Typography>
      </Box>
      <ResearchDatasets onAddLog={addLog} />
      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
            <Typography variant="h6" component="div">📊 High Volume Pairs</Typography>
            <Button variant="outlined" startIcon={<RefreshIcon />} onClick={() => fetchHighVolumePairs(showAllPairs ? 100 : 20)} disabled={loading}>Refresh</Button>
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
                          <Typography variant="caption" color="text.secondary">${pair.price.toFixed(2)} ({pair.price_change_percent_24h > 0 ? '+' : ''}{pair.price_change_percent_24h.toFixed(2)}%)</Typography>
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
        <Typography variant="body2"><strong>Tip:</strong> The research data sets above feed the Lag Analysis and Training &amp; Backtest tabs. The pair downloads below are saved as CSV files and can be added to the research store with the button above.</Typography>
      </Alert>
    </Container>
  );
}

export default PairsMonitor;
