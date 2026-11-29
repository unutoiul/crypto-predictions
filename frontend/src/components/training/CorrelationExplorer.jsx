import { useState, useEffect, useMemo } from 'react';
import { Alert, Box, Chip, FormControl, InputLabel, MenuItem, Select } from '@mui/material';
import api from '../../services/api';
import { correlationOptions } from '../../theme/charts';
import Chart from '../common/Chart';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import TradingViewWidget from './TradingViewWidget';

const isBtc = (file) => file.symbol?.toUpperCase() === 'BTC';
const fileLabel = (file) => `${file.symbol} (${file.interval}, ${file.start_date} → ${file.end_date})`;

/** Same-time correlation of downloaded coins against a downloaded BTC file. */
function CorrelationExplorer({ onAddLog }) {
  const [files, setFiles] = useState([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [filesError, setFilesError] = useState('');
  const [baseName, setBaseName] = useState('');
  const [altNames, setAltNames] = useState([]);
  const [correlations, setCorrelations] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  const fileIndex = useMemo(() => new Map(files.filter((f) => f.filename).map((f) => [f.filename, f])), [files]);
  const baseFile = fileIndex.get(baseName);
  const compareSymbols = useMemo(
    () => altNames.map((name) => fileIndex.get(name)).filter(Boolean).map((f) => `BINANCE:${f.symbol}USDT`),
    [altNames, fileIndex]
  );

  useEffect(() => {
    setFilesLoading(true);
    api
      .files()
      .then((data) => setFiles(data.files || []))
      .catch((e) => {
        setFilesError(e.message);
        log(`Error loading downloaded files: ${e.message}`, 'error');
      })
      .finally(() => setFilesLoading(false));
  }, []);

  // Default base: the latest BTC download.
  useEffect(() => {
    if (files.length === 0 || baseName) return;
    const latest = files.filter(isBtc).sort((a, b) => new Date(b.downloaded_at) - new Date(a.downloaded_at))[0];
    if (latest) setBaseName(latest.filename);
  }, [files, baseName]);

  // Default comparison: the first three other coins.
  useEffect(() => {
    if (files.length === 0 || altNames.length > 0) return;
    setAltNames(files.filter((f) => !isBtc(f)).slice(0, 3).map((f) => f.filename));
  }, [files, altNames]);

  useEffect(() => {
    if (!baseName || altNames.length === 0) {
      setCorrelations([]);
      return;
    }
    setLoading(true);
    setError('');
    api
      .correlations(baseName, altNames)
      .then((data) => setCorrelations(data.correlations || []))
      .catch((e) => {
        setError(e.message);
        log(`Error loading correlations: ${e.message}`, 'error');
      })
      .finally(() => setLoading(false));
  }, [baseName, altNames]);

  const options = (list) => list.map((f) => <MenuItem key={f.filename} value={f.filename}>{fileLabel(f)}</MenuItem>);

  return (
    <SectionCard
      title="Base vs Alt Correlations"
      subtitle="Select a base from downloaded data and compare against alt coins."
      actions={(
        <>
          <FormControl size="small" sx={{ minWidth: 180 }}>
            <InputLabel id="base-symbol-label">Base</InputLabel>
            <Select labelId="base-symbol-label" label="Base" value={baseName} onChange={(e) => setBaseName(e.target.value)}>
              {options(files.filter(isBtc))}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 260 }}>
            <InputLabel id="alt-symbols-label">Alt Coins</InputLabel>
            <Select
              labelId="alt-symbols-label"
              label="Alt Coins"
              multiple
              value={altNames}
              onChange={(e) => setAltNames(e.target.value)}
              renderValue={(selected) => (
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                  {selected.map((value) => <Chip key={value} label={fileIndex.get(value)?.symbol || value} size="small" />)}
                </Box>
              )}
            >
              {options(files.filter((f) => !isBtc(f)))}
            </Select>
          </FormControl>
        </>
      )}
    >
      {filesLoading && <Loading />}
      {!filesLoading && filesError && <Alert severity="error" sx={{ mb: 2 }}>{filesError}</Alert>}
      {!filesLoading && !filesError && files.length === 0 && (
        <Alert severity="warning">No downloaded data files found. Download data first to enable correlations.</Alert>
      )}
      {!filesLoading && baseFile?.symbol && (
        <Box sx={{ mb: 2 }}>
          <TradingViewWidget symbol={`BINANCE:${baseFile.symbol}USDT`} compareSymbols={compareSymbols} height="420px" />
        </Box>
      )}
      {loading && <Loading size={24} py={2} />}
      {!loading && error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {!loading && correlations.length > 0 && (
        <Chart options={correlationOptions({
          categories: correlations.map((item) => item.symbol),
          values: correlations.map((item) => item.correlation ?? null),
        })} />
      )}
    </SectionCard>
  );
}

export default CorrelationExplorer;
