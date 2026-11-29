import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert, Autocomplete, Box, Button, Chip, CircularProgress, TextField, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import CloudDownloadIcon from '@mui/icons-material/CloudDownload';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import api from '../../services/api';
import { useJob, findActiveJob } from '../../hooks/useJob';
import { TF_NAME } from '../../utils/pipeline';
import JobProgress from '../common/JobProgress';

const DAY_MS = 86400000;
const PRESETS = [{ label: '6 months', days: 182 }, { label: '1 year', days: 365 }, { label: '2 years', days: 730 }];
const THRESHOLDS = [2, 2.5, 3, 4];
const MEMORY_WARN_GB = 3;
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);
const dayMs = (iso) => new Date(`${iso}T00:00:00Z`).getTime();

/**
 * What a new study looks at: coins, period, timeframes and how large a Bitcoin move counts as an
 * impact. It also says whether the one-minute bars for that choice are stored, and fetches them.
 */
function StudyForm({ options, busy, onRun, onDataChanged }) {
  const { leader } = options.defaults;
  const stored = useMemo(() => Object.fromEntries(options.stored.map((row) => [row.symbol, row])), [options.stored]);
  const known = useMemo(
    () => [...new Set([...options.defaults.coins, ...options.stored.map((row) => row.symbol)])].filter((s) => s !== leader),
    [options, leader]
  );
  const [coins, setCoins] = useState(() => {
    const ready = options.defaults.coins.filter((coin) => stored[coin]);
    return ready.length ? ready : options.defaults.coins;
  });
  const [end, setEnd] = useState(() => stored[leader]?.last || isoDay(Date.now() - DAY_MS));
  const [start, setStart] = useState(() => {
    const last = stored[leader]?.last || isoDay(Date.now() - DAY_MS);
    const wanted = isoDay(dayMs(last) - (options.defaults.history_days - 1) * DAY_MS);
    // when the stored bars begin a few days after the suggested start, begin where they do
    const firsts = [leader, ...options.defaults.coins].map((symbol) => stored[symbol]?.first).filter(Boolean).sort();
    const begins = firsts.at(-1);
    return begins && begins > wanted && dayMs(begins) - dayMs(wanted) <= 31 * DAY_MS ? begins : wanted;
  });
  const [timeframes, setTimeframes] = useState(options.defaults.timeframes);
  const [threshold, setThreshold] = useState(options.defaults.threshold);
  const [cover, setCover] = useState(null);
  const [error, setError] = useState('');
  const [downloadId, setDownloadId] = useState(null);

  const symbols = useMemo(() => [leader, ...coins], [leader, coins]);
  const validDates = Boolean(start && end && start < end);

  const check = useCallback(async () => {
    if (!validDates || coins.length === 0) {
      setCover(null);
      return;
    }
    try {
      setCover(await api.pipelineCoverage(symbols, start, end));
    } catch (e) {
      setCover(null);
    }
  }, [symbols, start, end, validDates, coins.length]);

  useEffect(() => {
    const timer = setTimeout(check, 350);       // wait for the typing to stop
    return () => clearTimeout(timer);
  }, [check]);

  useEffect(() => {
    findActiveJob('download').then((id) => id && setDownloadId(id));
  }, []);

  const download = useJob(downloadId, () => {
    check();
    if (onDataChanged) onDataChanged();
  });
  const downloading = Boolean(download) && (download.status === 'queued' || download.status === 'running');

  const fetchData = async () => {
    setError('');
    try {
      const started = await api.startDownload({ symbols, start, end });
      setDownloadId(started.id);
    } catch (e) {
      setError(e.message);
    }
  };

  const allStored = () => {
    const rows = symbols.map((symbol) => stored[symbol]).filter(Boolean);
    if (!rows.length) return;
    setStart(rows.map((row) => row.first).sort().at(-1));
    setEnd(rows.map((row) => row.last).sort()[0]);
  };

  const months = validDates ? Math.max(1, Math.round((dayMs(end) - dayMs(start)) / (30.4 * DAY_MS))) : 0;
  // what a study keeps in memory: the minute path plus the inputs of the busiest timeframe, per coin and minute
  const bytesPerMinute = timeframes.includes('5m') ? 70 : timeframes.includes('15m') ? 30 : 20;
  const memoryGb = validDates ? ((dayMs(end) - dayMs(start)) / 60000) * symbols.length * bytesPerMinute / 1e9 : 0;
  const share = (symbol) => cover?.coverage[symbol];
  const absent = cover ? symbols.filter((symbol) => !share(symbol) || share(symbol).bars === 0) : [];
  const partial = cover ? symbols.filter((symbol) => share(symbol)?.bars > 0 && share(symbol).coverage < 0.98) : [];
  const canRun = !busy && !downloading && validDates && coins.length > 0 && timeframes.length > 0 && cover && absent.length === 0;
  const downloadButton = (
    <Button color="inherit" size="small" onClick={fetchData} disabled={downloading}
      startIcon={downloading ? <CircularProgress size={14} color="inherit" /> : <CloudDownloadIcon />}>
      {downloading ? 'Downloading…' : 'Download'}
    </Button>
  );

  return (
    <>
      <Autocomplete multiple freeSolo size="small" options={known} value={coins} sx={{ mb: 2 }}
        onChange={(event, value) => setCoins([...new Set(value.map((v) => v.trim().toUpperCase()).filter((v) => v && v !== leader))])}
        renderTags={(value, getTagProps) => value.map((coin, index) => {
          const { key, ...tag } = getTagProps({ index });
          return <Chip key={key} size="small" label={coin} color={stored[coin] ? 'primary' : 'default'}
            variant={stored[coin] ? 'filled' : 'outlined'} {...tag} />;
        })}
        renderInput={(params) => (
          <TextField {...params} label={`Coins to study against ${leader}`}
            helperText="Filled chips have one-minute bars stored. Type a symbol and press Enter to add any coin traded against USDT on Binance." />
        )} />

      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 2 }}>
        <TextField size="small" type="date" label="From" value={start} onChange={(e) => setStart(e.target.value)}
          InputLabelProps={{ shrink: true }} sx={{ width: 170 }} />
        <TextField size="small" type="date" label="To" value={end} onChange={(e) => setEnd(e.target.value)}
          InputLabelProps={{ shrink: true }} sx={{ width: 170 }} />
        {PRESETS.map(({ label, days }) => {
          const wanted = end ? isoDay(dayMs(end) - (days - 1) * DAY_MS) : '';
          return (
            <Chip key={label} label={label} variant={start === wanted ? 'filled' : 'outlined'}
              color={start === wanted ? 'primary' : 'default'} aria-pressed={start === wanted}
              onClick={() => end && setStart(wanted)} />
          );
        })}
        <Chip label="All that is stored" variant="outlined" onClick={allStored} />
      </Box>

      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 3, mb: 2 }}>
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>Timeframes</Typography>
          <ToggleButtonGroup size="small" value={timeframes} aria-label="Timeframes"
            onChange={(event, value) => value.length && setTimeframes(options.timeframes.filter((tf) => value.includes(tf)))}>
            {options.timeframes.map((tf) => (
              <ToggleButton key={tf} value={tf} sx={{ minWidth: 56, textTransform: 'none' }} aria-label={`${TF_NAME[tf]} bars`}>{tf}</ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>
            A Bitcoin bar is an impact from
          </Typography>
          <ToggleButtonGroup size="small" exclusive value={threshold} aria-label="Impact threshold"
            onChange={(event, value) => value && setThreshold(value)}>
            {THRESHOLDS.map((value) => (
              <ToggleButton key={value} value={value} sx={{ minWidth: 56, textTransform: 'none' }}>{value}×</ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 260px' }}>
          {threshold}× means Bitcoin moved at least {threshold} times its usual amount for a bar of that length.
          A higher number gives fewer, larger impacts.
        </Typography>
      </Box>

      {!validDates && <Alert severity="warning" sx={{ mb: 2 }}>The period must end after it starts.</Alert>}
      {validDates && memoryGb > MEMORY_WARN_GB && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          This study would hold about {memoryGb.toFixed(1)} GB in memory ({months} months of one-minute bars for{' '}
          {symbols.length} coins). That can make the computer or the server run out of memory. Choose a shorter period
          or fewer coins, or leave out the 5-minute bars, which take most of it.
        </Alert>
      )}
      {cover && cover.ready && (
        <Alert severity="success" sx={{ mb: 2 }}>
          One-minute bars are stored for {symbols.length === 2 ? 'both coins' : `all ${symbols.length} coins`} over
          these {months} months.
        </Alert>
      )}
      {absent.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }} action={downloadButton}>
          Nothing is stored for {absent.join(', ')} in this period. Download fetches the one-minute bars from the
          Binance public archive: about {months * absent.length} monthly files, a few seconds each.
        </Alert>
      )}
      {absent.length === 0 && partial.length > 0 && (
        <Alert severity="info" sx={{ mb: 2 }} action={downloadButton}>
          Stored for part of the period only: {partial.map((symbol) => `${symbol} ${Math.round(share(symbol).coverage * 100)}%`).join(', ')}.
          The study uses what is there. Download fetches the rest; a coin listed later simply starts later.
        </Alert>
      )}
      {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
      <JobProgress job={downloading || download?.status === 'failed' ? download : null} />

      <Button variant="contained" size="large" disabled={!canRun} sx={{ mt: downloading ? 2 : 0 }}
        onClick={() => onRun({ coins, start, end, timeframes, threshold })}
        startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
        {busy ? 'Studying…' : 'Run the study'}
      </Button>
    </>
  );
}

export default StudyForm;
