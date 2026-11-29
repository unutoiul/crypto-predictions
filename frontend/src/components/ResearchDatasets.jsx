import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from '@mui/material';
import CloudDownloadIcon from '@mui/icons-material/CloudDownload';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import RefreshIcon from '@mui/icons-material/Refresh';
import researchApi from '../services/research';
import { useJob, findActiveJob } from './research/useJob';
import { JobProgress } from './research/widgets';
import { intFmt } from './research/format';

/**
 * Research data sets: one-minute bars for the market regimes studied in the paper,
 * fetched from the Binance public data archive into the local research store.
 */
function ResearchDatasets({ onAddLog }) {
  const [regimes, setRegimes] = useState([]);
  const [symbols, setSymbols] = useState([]);
  const [inventory, setInventory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [jobId, setJobId] = useState(null);
  const [importing, setImporting] = useState(false);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  const load = useCallback(async () => {
    setError('');
    try {
      const [regimeData, inventoryData] = await Promise.all([researchApi.regimes(), researchApi.inventory()]);
      setRegimes(regimeData.regimes || []);
      setSymbols(regimeData.symbols || []);
      setInventory(inventoryData.symbols || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    findActiveJob('download').then((id) => id && setJobId(id));
  }, [load]);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed') {
      const problems = finished.result?.problems || [];
      log(
        problems.length ? `Download finished; no data for ${problems.join(', ')}` : '✅ Research data download finished',
        problems.length ? 'error' : 'success'
      );
    } else {
      log(`❌ Research data download failed: ${finished.error}`, 'error');
    }
    load();
  });
  const busy = job && (job.status === 'queued' || job.status === 'running');

  const download = async (names) => {
    try {
      log(`📥 Downloading research data: ${names.join(', ')}`, 'info');
      const started = await researchApi.startDownload({ regimes: names });
      setJobId(started.id);
    } catch (e) {
      setError(e.message);
      log(`❌ ${e.message}`, 'error');
    }
  };

  const importCsv = async () => {
    setImporting(true);
    try {
      const result = await researchApi.importCsv();
      const count = result.imported.length;
      log(
        count ? `Added ${count} downloaded file(s) to the research store` : 'No 1m files to add to the research store',
        count ? 'success' : 'info'
      );
      load();
    } catch (e) {
      setError(e.message);
    } finally {
      setImporting(false);
    }
  };

  const missing = regimes.filter((r) => !r.ready).map((r) => r.name);

  return (
    <Card elevation={3} sx={{ mb: 3 }}>
      <CardContent>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 1, mb: 1 }}>
          <Box>
            <Typography variant="h6">🔬 Research Data Sets</Typography>
            <Typography variant="body2" color="text.secondary">
              One-minute bars for the market regimes of the BTC → altcoin study, from the Binance public data archive
              (checksums verified). Needed for the Lag Analysis and Training tabs.
            </Typography>
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button variant="outlined" startIcon={<RefreshIcon />} onClick={load} disabled={loading}>
              Refresh
            </Button>
            <Button
              variant="contained"
              startIcon={<CloudDownloadIcon />}
              onClick={() => download(missing)}
              disabled={busy || missing.length === 0}
            >
              {missing.length === 0 ? 'All downloaded' : `Download missing (${missing.length})`}
            </Button>
          </Box>
        </Box>

        {symbols.length > 0 && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mb: 1.5 }}>
            {symbols.map((symbol, i) => (
              <Chip key={symbol} size="small" variant="outlined" label={i === 0 ? `${symbol} (leader)` : symbol} />
            ))}
          </Box>
        )}

        {error && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>
            {error}
          </Alert>
        )}

        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
            <CircularProgress />
          </Box>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell><strong>Regime</strong></TableCell>
                  <TableCell><strong>Dates (UTC)</strong></TableCell>
                  <TableCell><strong>Stored</strong></TableCell>
                  <TableCell align="right"><strong>Action</strong></TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {regimes.map((regime) => {
                  const gaps = Object.entries(regime.coverage || {})
                    .filter(([, c]) => c.coverage < 0.99)
                    .map(([symbol, c]) => `${symbol} ${Math.round(c.coverage * 100)}%`);
                  return (
                    <TableRow key={regime.name} hover>
                      <TableCell>{regime.label}</TableCell>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>
                        {regime.start} → {regime.end}
                      </TableCell>
                      <TableCell>
                        <Tooltip title={gaps.length ? `Incomplete: ${gaps.join(', ')}` : 'Every symbol is complete'} arrow>
                          <Chip
                            size="small"
                            icon={regime.ready ? <CheckCircleIcon /> : undefined}
                            color={regime.ready ? 'success' : 'default'}
                            variant={regime.ready ? 'filled' : 'outlined'}
                            label={`${regime.symbols_ready} / ${regime.symbols_total} symbols`}
                          />
                        </Tooltip>
                      </TableCell>
                      <TableCell align="right">
                        <Button size="small" onClick={() => download([regime.name])} disabled={busy}>
                          {regime.ready ? 'Re-check' : 'Download'}
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        <JobProgress job={job} />

        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mt: 2 }}>
          <Typography variant="caption" color="text.secondary">
            Research store: {inventory.length} symbol(s),{' '}
            {intFmt(inventory.reduce((total, row) => total + row.bars, 0))} one-minute bars.
          </Typography>
          <Button size="small" onClick={importCsv} disabled={importing}>
            {importing ? 'Adding…' : 'Add the 1m files downloaded below to the research store'}
          </Button>
        </Box>
      </CardContent>
    </Card>
  );
}

export default ResearchDatasets;
