import { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Box, Button, Divider, LinearProgress, Typography } from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import QueryStatsIcon from '@mui/icons-material/QueryStats';
import api from '../../services/api';
import { useMarketScan } from '../../hooks/useMarketScan';
import { marketRows } from '../../utils/market';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import DownloadControls from './DownloadControls';
import MarketSummary from './MarketSummary';
import LagProfile from './LagProfile';
import MarketTable from './MarketTable';

/**
 * The market screen: the lead assets, every coin ranked by liquidity with its reaction to the
 * leaders, and the download of the selected coins' candles to CSV files on the backend.
 */
function PairDownloader({ onAddLog, onDownloaded }) {
  const [universe, setUniverse] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState([]);
  const [skippedLeaders, setSkippedLeaders] = useState([]);
  const [progress, setProgress] = useState(null);

  const addLog = (message, type = 'info') => onAddLog && onAddLog(message, type);
  const scan = useMarketScan(addLog);

  const loadUniverse = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setUniverse(await api.marketUniverse());
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUniverse();
  }, [loadUniverse]);

  const leadAssets = (universe?.leaders || []).map((leader) => leader.symbol);
  const leaders = leadAssets.filter((symbol) => !skippedLeaders.includes(symbol));
  // the table shows, and the reaction reads, only the lead assets that are ticked
  const measured = (scan.result?.leaders || leadAssets).filter((symbol) => leaders.includes(symbol));
  const rows = useMemo(() => marketRows(universe, scan.result, measured), [universe, scan.result, measured.join(',')]);   // eslint-disable-line react-hooks/exhaustive-deps

  const select = (symbols, checked) =>
    setSelected((current) => (checked ? [...new Set([...current, ...symbols])] : current.filter((s) => !symbols.includes(s))));
  const toggleLeader = (symbol) =>
    setSkippedLeaders((current) => (current.includes(symbol) ? current.filter((s) => s !== symbol) : [...current, symbol]));

  const download = async ({ startDate, endDate, timeframe, perFile }) => {
    const symbols = [...leaders, ...selected];
    const failed = [];
    addLog(`Downloading ${symbols.length} pairs (${timeframe}, ${startDate} to ${endDate}), about ${perFile.toLocaleString()} candles each`);
    for (let done = 0; done < symbols.length; done += 1) {
      const symbol = symbols[done];
      setProgress({ done, total: symbols.length, current: symbol });
      try {
        const data = await api.downloadPair(symbol, { interval: timeframe, startDate, endDate }, addLog);
        addLog(`(${done + 1}/${symbols.length}) ${symbol}: ${data.count.toLocaleString()} candles saved to ${data.saved_to}`,
          data.count > 0 ? 'success' : 'warning');
      } catch (e) {
        failed.push(symbol);
        addLog(`(${done + 1}/${symbols.length}) ${symbol} failed: ${e.message}`, 'error');
      }
    }
    setProgress(null);
    addLog(failed.length ? `Download finished; failed for ${failed.join(', ')}` : `All ${symbols.length} downloads completed`,
      failed.length ? 'error' : 'success');
    if (onDownloaded) onDownloaded();
  };

  return (
    <SectionCard
      title="Market Universe"
      subtitle="Every coin trading against USDT on Binance, ranked by how often it trades. The less a coin trades, the later it follows BTC and ETH: pick the lead assets and the coins whose candles you want."
      actions={(
        <>
          <Button variant="outlined" startIcon={<QueryStatsIcon />} onClick={scan.start} disabled={scan.running}>
            {scan.running ? 'Measuring lag…' : 'Measure lag again'}
          </Button>
          <Button variant="outlined" startIcon={<RefreshIcon />} onClick={loadUniverse} disabled={loading}>
            Refresh
          </Button>
        </>
      )}
    >
      {error && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Could not load the market from {api.baseUrl}: {error}
        </Alert>
      )}
      {scan.error && <Alert severity="warning" sx={{ mb: 2 }}>The lag scan did not finish: {scan.error}</Alert>}
      {!universe && loading && <Loading />}

      {universe && (
        // while refreshing, the previous numbers stay in place
        <Box sx={{ opacity: loading ? 0.5 : 1, transition: 'opacity 0.2s' }}>
          <MarketSummary universe={universe} rows={rows} scan={scan.result} scanning={scan.running}
            includedLeaders={leaders} onToggleLeader={toggleLeader} />
          {scan.running && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5 }}>
              <LinearProgress variant="determinate" value={scan.progress} sx={{ flex: 1, height: 6, borderRadius: 3 }} />
              <Typography variant="caption" color="text.secondary">
                Measuring the lag of every coin{scan.detail ? `: ${scan.detail}` : '…'}
              </Typography>
            </Box>
          )}
          {measured.length === 0 && (
            <Alert severity="info" sx={{ mb: 1.5 }}>Tick BTC or ETH above to see how each coin follows it.</Alert>
          )}
          <MarketTable rows={rows} tiers={universe.tiers} leaders={measured} scan={scan.result}
            selected={selected} onSelect={select} />
          <LagProfile rows={rows} leaders={measured} scan={scan.result} />
          <Divider sx={{ my: 2 }} />
          <DownloadControls leaders={leaders} selected={selected} onRemove={(symbol) => select([symbol], false)}
            onClear={() => setSelected([])} progress={progress} onDownload={download} />
        </Box>
      )}
    </SectionCard>
  );
}

export default PairDownloader;
