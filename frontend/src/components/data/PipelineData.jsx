import { useEffect, useMemo, useState } from 'react';
import { Alert, Autocomplete, Box, Button, Chip, CircularProgress, TableCell, TableRow, TextField, Typography } from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import CloudDownloadIcon from '@mui/icons-material/CloudDownload';
import api from '../../services/api';
import { useJob, findActiveJob } from '../../hooks/useJob';
import { usePipeline } from '../../hooks/usePipeline';
import { intFmt } from '../../utils/format';
import DataTable from '../common/DataTable';
import JobProgress from '../common/JobProgress';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';

const DAY_MS = 86400000;
const MAX = 'max';
const PRESETS = [{ label: '6 months', days: 182 }, { label: '1 year', days: 365 }, { label: '2 years', days: 730 },
  { label: '4 years', days: 1461 }, { label: 'Max: since each coin was listed', days: MAX }];
const SECONDS_PER_FILE = 1.2;     // one coin-month from the Binance archive, four at a time
const MB_PER_FILE = 1.2;          // one coin-month on disk
const EARLIEST = '2017-01-01';    // before Binance's first USDT pairs
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);
const monthsBetween = (from, to) => Math.max(1, Math.round((new Date(to) - new Date(from)) / (30.44 * DAY_MS)));

/**
 * One-minute bars for the four steps: choose coins and how far back, and they are fetched from
 * the Binance public archive into the research store. The Analysis tab studies what is stored here.
 */
function PipelineData({ onAddLog, onNavigate }) {
  const { options, refreshOptions } = usePipeline();
  const [coins, setCoins] = useState(null);
  const [days, setDays] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [error, setError] = useState('');
  const [listings, setListings] = useState({});
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  useEffect(() => {
    findActiveJob('download').then((id) => id && setJobId(id));
  }, []);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed') {
      const problems = finished.result?.problems || [];
      log(problems.length ? `Download finished; no data for ${problems.join(', ')}` : 'Bars downloaded', problems.length ? 'error' : 'success');
    } else {
      log(`Download failed: ${finished.error}`, 'error');
    }
    refreshOptions();
  });
  const busy = Boolean(job) && (job.status === 'queued' || job.status === 'running');

  const leader = options?.defaults.leader;
  const chosen = coins ?? options?.defaults.coins ?? [];
  const span = days ?? options?.defaults.history_days ?? 365;
  const known = useMemo(
    () => (options ? [...new Set([...options.defaults.coins, ...options.stored.map((row) => row.symbol)])].filter((s) => s !== leader) : []),
    [options, leader]
  );
  const symbols = useMemo(() => (leader ? [leader, ...chosen] : chosen), [leader, chosen]);
  const missingListings = symbols.filter((symbol) => !(symbol in listings));

  // "Max" needs each coin's first day on Binance; they are asked for once and kept
  useEffect(() => {
    if (span !== MAX || missingListings.length === 0) return;
    api.pipelineListings(missingListings)
      .then((data) => setListings((current) => ({ ...current, ...data.listings })))
      .catch((e) => setError(e.message));
  }, [span, missingListings.join(',')]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (!options) return <SectionCard title="Bars for the four steps"><Loading /></SectionCard>;

  const end = isoDay(Date.now() - DAY_MS);
  const isMax = span === MAX;
  const start = isMax ? EARLIEST : isoDay(Date.now() - span * DAY_MS);
  const firstDay = (symbol) => (isMax ? listings[symbol] : (listings[symbol] && listings[symbol] > start ? listings[symbol] : start));
  const ready = !isMax || missingListings.length === 0;
  const unlisted = isMax ? symbols.filter((symbol) => symbol in listings && listings[symbol] === null) : [];
  const files = symbols.reduce((total, symbol) => total + (firstDay(symbol) ? monthsBetween(firstDay(symbol), end) : 0), 0);
  const minutes = Math.max(1, Math.round((files * SECONDS_PER_FILE) / 60));
  const sizeGb = (files * MB_PER_FILE) / 1024;
  const oldest = isMax ? symbols.filter((symbol) => listings[symbol]).sort((a, b) => listings[a].localeCompare(listings[b])) : [];

  const download = async () => {
    setError('');
    try {
      const started = await api.startDownload({ symbols, start, end, from_listing: isMax });
      setJobId(started.id);
      log(isMax
        ? `Downloading one-minute bars for ${symbols.length} coins, each from its listing day to ${end}`
        : `Downloading one-minute bars for ${symbols.length} coins, ${start} to ${end}`);
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <SectionCard
      title="Bars for the four steps"
      subtitle={`One-minute bars of ${leader} and the coins you want to study, from the Binance public archive (checksums verified). The 5-minute to 1-hour bars of the Analysis, Training and Backtest tabs are built from them.`}
      actions={onNavigate && (
        <Button variant="outlined" endIcon={<ArrowForwardIcon />} onClick={() => onNavigate('/analysis')} sx={{ textTransform: 'none' }}>
          Study what is stored
        </Button>
      )}
    >
      <Autocomplete multiple freeSolo size="small" options={known} value={chosen} sx={{ mb: 2 }}
        onChange={(event, value) => setCoins([...new Set(value.map((v) => v.trim().toUpperCase()).filter((v) => v && v !== leader))])}
        renderTags={(value, getTagProps) => value.map((coin, index) => {
          const { key, ...tag } = getTagProps({ index });
          return <Chip key={key} size="small" label={coin} {...tag} />;
        })}
        renderInput={(params) => (
          <TextField {...params} label={`Coins (${leader} is always included)`}
            helperText="Type a symbol and press Enter to add any coin traded against USDT on Binance." />
        )} />
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 2 }}>
        <Typography variant="body2" color="text.secondary">How far back:</Typography>
        {PRESETS.map((preset) => (
          <Chip key={preset.label} label={preset.label} color={span === preset.days ? 'primary' : 'default'}
            variant={span === preset.days ? 'filled' : 'outlined'} aria-pressed={span === preset.days}
            onClick={() => setDays(preset.days)} />
        ))}
      </Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        {!ready && 'Asking Binance when each coin was listed…'}
        {ready && isMax && oldest.length > 0 && (
          <>Each coin from its first day on Binance: {oldest.map((symbol) => `${symbol} ${listings[symbol].slice(0, 7)}`).join(', ')}. </>
        )}
        {ready && !isMax && `${start} to ${end}. `}
        {ready && `About ${files.toLocaleString()} monthly files, ${(sizeGb >= 1 ? `${sizeGb.toFixed(1)} GB` : `${Math.round(sizeGb * 1024)} MB`)} on disk, ${minutes} minute${minutes === 1 ? '' : 's'}. Months already stored are skipped.`}
      </Typography>
      {unlisted.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>Binance does not list {unlisted.join(', ')} against USDT; nothing can be downloaded for it.</Alert>
      )}
      {ready && isMax && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Storing all of it is fine; studying all of it at once is not: a study holds every minute of every coin in
          memory, about {(files * 44000 * 70 / 1e9).toFixed(1)} GB for this choice. In the Analysis tab, choose a
          period of up to two or three years at a time.
        </Alert>
      )}
      <Button variant="contained" onClick={download} disabled={busy || chosen.length === 0 || !ready}
        startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <CloudDownloadIcon />}>
        {busy ? 'Downloading…' : 'Download'}
      </Button>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        Training keeps the first four months for learning only and tests on the rest month by month, so a year is a
        sensible minimum and two years test better.
      </Typography>
      {error && <Alert severity="error" sx={{ mt: 2 }} onClose={() => setError('')}>{error}</Alert>}
      <JobProgress job={job} />

      <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>Stored one-minute bars</Typography>
      {options.stored.length === 0 ? (
        <Typography variant="body2" color="text.secondary">Nothing is stored yet.</Typography>
      ) : (
        <DataTable columns={[{ label: 'Coin', align: 'left' }, { label: 'From', align: 'left' }, { label: 'To', align: 'left' }, 'Months', 'One-minute bars']}
          maxHeight={300}>
          {options.stored.map((row) => (
            <TableRow key={row.symbol} hover>
              <TableCell>{row.symbol}{row.symbol === leader ? ' (leader)' : ''}</TableCell>
              <TableCell>{row.first}</TableCell>
              <TableCell>{row.last}</TableCell>
              <TableCell align="right">{row.months}</TableCell>
              <TableCell align="right">{intFmt(row.bars)}</TableCell>
            </TableRow>
          ))}
        </DataTable>
      )}
    </SectionCard>
  );
}

export default PipelineData;
