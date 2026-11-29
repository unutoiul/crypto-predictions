import { useState, useEffect, useMemo } from 'react';
import {
  Box,
  Container,
  Typography,
  Alert,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Card,
  CardContent,
  CircularProgress,
  Chip,
} from '@mui/material';
import BacktestLab from './BacktestLab';
import TradingViewWidget from './TradingViewWidget';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';

function TrainingMonitor({ onAddLog }) {
  const API_BASE = import.meta.env.VITE_API_URL;
  const [dataFiles, setDataFiles] = useState([]);
  const [dataLoading, setDataLoading] = useState(false);
  const [dataError, setDataError] = useState('');
  const [baseFileName, setBaseFileName] = useState('');
  const [altFileNames, setAltFileNames] = useState([]);
  const [correlations, setCorrelations] = useState([]);
  const [correlationLoading, setCorrelationLoading] = useState(false);
  const [correlationError, setCorrelationError] = useState('');


  const fileIndex = useMemo(() => {
    const index = new Map();
    dataFiles.forEach((file) => {
      if (file.filename) {
        index.set(file.filename, file);
      }
    });
    return index;
  }, [dataFiles]);

  const baseFile = useMemo(() => fileIndex.get(baseFileName), [fileIndex, baseFileName]);
  const altFiles = useMemo(() => altFileNames.map((name) => fileIndex.get(name)).filter(Boolean), [altFileNames, fileIndex]);

  const compareSymbols = useMemo(
    () => altFiles.map((file) => `BINANCE:${file.symbol}USDT`),
    [altFiles]
  );

  const formatFileLabel = (file) => (
    `${file.symbol} (${file.interval}, ${file.start_date} → ${file.end_date})`
  );

  const loadDownloadedFiles = async () => {
    setDataLoading(true);
    setDataError('');
    try {
      const response = await fetch(`${API_BASE}/api/data/list`);
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }
      const data = await response.json();
      setDataFiles(data.files || []);
    } catch (error) {
      setDataError(error.message);
      if (onAddLog) {
        onAddLog(`Error loading downloaded files: ${error.message}`, 'error');
      }
    } finally {
      setDataLoading(false);
    }
  };

  useEffect(() => {
    loadDownloadedFiles();
  }, []);

  useEffect(() => {
    if (dataFiles.length === 0) {
      return;
    }
    if (!baseFileName) {
      const btcFiles = dataFiles
        .filter((file) => file.symbol?.toUpperCase() === 'BTC')
        .sort((a, b) => new Date(b.downloaded_at) - new Date(a.downloaded_at));
      if (btcFiles.length > 0) {
        setBaseFileName(btcFiles[0].filename);
      }
    }
  }, [dataFiles, baseFileName]);

  useEffect(() => {
    if (dataFiles.length === 0) {
      return;
    }
    if (altFileNames.length === 0) {
      const defaultAlts = dataFiles
        .filter((file) => file.symbol?.toUpperCase() !== 'BTC')
        .slice(0, 3)
        .map((file) => file.filename);
      setAltFileNames(defaultAlts);
    }
  }, [dataFiles, altFileNames]);

  useEffect(() => {
    const fetchCorrelations = async () => {
      if (!baseFileName || altFileNames.length === 0) {
        setCorrelations([]);
        return;
      }
      setCorrelationLoading(true);
      setCorrelationError('');
      try {
        const params = new URLSearchParams({
          base_file: baseFileName,
          alt_files: altFileNames.join(',')
        });
        const response = await fetch(`${API_BASE}/api/data/correlations?${params.toString()}`);
        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }
        const data = await response.json();
        setCorrelations(data.correlations || []);
      } catch (error) {
        setCorrelationError(error.message);
        if (onAddLog) {
          onAddLog(`Error loading correlations: ${error.message}`, 'error');
        }
      } finally {
        setCorrelationLoading(false);
      }
    };

    fetchCorrelations();
  }, [baseFileName, altFileNames]);

  const correlationChartOptions = {
    chart: { type: 'column', backgroundColor: '#ffffff', height: 260 },
    title: { text: 'Correlation vs Base', style: { color: '#212121', fontWeight: '600' } },
    xAxis: {
      categories: correlations.map((item) => item.symbol),
      labels: { style: { color: '#616161' } },
    },
    yAxis: {
      title: { text: 'Correlation', style: { color: '#424242' } },
      min: -1,
      max: 1,
      gridLineColor: '#e0e0e0',
    },
    series: [
      {
        name: 'Correlation',
        data: correlations.map((item) => item.correlation ?? null),
        color: '#0288d1',
      }
    ],
    credits: { enabled: false },
    legend: { enabled: false },
    tooltip: {
      formatter: function () {
        if (this.point.y === null) {
          return '<b>N/A</b>';
        }
        return `<b>${this.point.y.toFixed(2)}</b>`;
      }
    },
  };

  return (
    <Container maxWidth="xl" >
      <Box sx={{ mb: 2 }}>
        <Typography variant="h5" gutterBottom>🎓 Training &amp; Backtest</Typography>
        <Typography variant="body2" color="text.secondary">
          Train the lag-strategy models on a market regime, test them on the week they have not seen, and check
          whether the result survives realistic trading conditions.
        </Typography>
      </Box>

      <BacktestLab onAddLog={onAddLog} />

      <Card elevation={3} sx={{ mb: 3 }}>
        <CardContent>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
            <Box>
              <Typography variant="h6">📈 Base vs Alt Correlations</Typography>
              <Typography variant="body2" color="text.secondary">
                Select a base from downloaded data and compare against alt coins.
              </Typography>
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center' }}>
              <FormControl size="small" sx={{ minWidth: 180 }}>
                <InputLabel id="base-symbol-label">Base</InputLabel>
                <Select
                  labelId="base-symbol-label"
                  label="Base"
                  value={baseFileName}
                  onChange={(event) => setBaseFileName(event.target.value)}
                >
                  {dataFiles
                    .filter((file) => file.symbol?.toUpperCase() === 'BTC')
                    .map((file) => (
                      <MenuItem key={file.filename} value={file.filename}>
                        {formatFileLabel(file)}
                      </MenuItem>
                    ))}
                </Select>
              </FormControl>
              <FormControl size="small" sx={{ minWidth: 260 }}>
                <InputLabel id="alt-symbols-label">Alt Coins</InputLabel>
                <Select
                  labelId="alt-symbols-label"
                  label="Alt Coins"
                  multiple
                  value={altFileNames}
                  onChange={(event) => setAltFileNames(event.target.value)}
                  renderValue={(selected) => (
                    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                      {selected.map((value) => (
                        <Chip key={value} label={fileIndex.get(value)?.symbol || value} size="small" />
                      ))}
                    </Box>
                  )}
                >
                  {dataFiles
                    .filter((file) => file.symbol?.toUpperCase() !== 'BTC')
                    .map((file) => (
                      <MenuItem key={file.filename} value={file.filename}>
                        {formatFileLabel(file)}
                      </MenuItem>
                    ))}
                </Select>
              </FormControl>
            </Box>
          </Box>

          {dataLoading && (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 3 }}>
              <CircularProgress />
            </Box>
          )}

          {!dataLoading && dataError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {dataError}
            </Alert>
          )}

          {!dataLoading && dataFiles.length === 0 && !dataError && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              No downloaded data files found. Download data first to enable correlations.
            </Alert>
          )}

          {!dataLoading && dataFiles.length > 0 && baseFile?.symbol && (
            <Box sx={{ mb: 2 }}>
              <TradingViewWidget
                symbol={`BINANCE:${baseFile.symbol}USDT`}
                compareSymbols={compareSymbols}
                height="420px"
              />
            </Box>
          )}

          {correlationLoading && (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 2 }}>
              <CircularProgress size={24} />
            </Box>
          )}

          {!correlationLoading && correlationError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {correlationError}
            </Alert>
          )}

          {!correlationLoading && correlations.length > 0 && (
            <HighchartsReact highcharts={Highcharts} options={correlationChartOptions} />
          )}
        </CardContent>
      </Card>

    </Container>
  );
}

export default TrainingMonitor;
