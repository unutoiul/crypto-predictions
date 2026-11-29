import { useState } from 'react';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  LinearProgress,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';

const TIMEFRAME_MINUTES = { '1m': 1, '5m': 5, '15m': 15 };
const PRESETS = [{ label: 'Last 24 h', days: 1 }, { label: '7 days', days: 7 }, { label: '30 days', days: 30 }];
const MAX_CHIPS = 24;
const DAY_MS = 86400000;

const isoDay = (date) => date.toISOString().slice(0, 10);
const daysAgo = (days) => isoDay(new Date(Date.now() - days * DAY_MS));

function estimateCandles(start, end, timeframe) {
  if (!start || !end) return 0;
  const startMs = new Date(`${start}T00:00:00Z`).getTime();
  const endMs = new Date(`${end}T23:59:59Z`).getTime();
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) return 0;
  return Math.max(1, Math.floor((endMs - startMs) / (TIMEFRAME_MINUTES[timeframe] * 60000)) + 1);
}

/**
 * What to download and for which dates. `leaders` are the lead assets that go with the selection.
 * `progress` is { done, total, current } while a download runs; `onDownload` gets the dates and timeframe.
 */
function DownloadControls({ leaders, selected, onRemove, onClear, progress, onDownload }) {
  const [startDate, setStartDate] = useState(() => daysAgo(1));
  const [endDate, setEndDate] = useState(() => isoDay(new Date()));
  const [timeframe, setTimeframe] = useState('1m');

  const files = leaders.length + selected.length;
  const perFile = estimateCandles(startDate, endDate, timeframe);
  const ready = files > 0 && perFile > 0 && !progress;
  const dateField = (label, value, setValue) => (
    <TextField size="small" type="date" label={label} value={value || ''} InputLabelProps={{ shrink: true }}
      onChange={(e) => setValue(e.target.value)} sx={{ width: 170 }} />
  );

  return (
    <>
      <Typography variant="subtitle2" sx={{ mb: 1 }}>Download candles</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75, mb: 2 }}>
        {leaders.map((symbol) => <Chip key={symbol} size="small" variant="outlined" label={`${symbol} · lead`} />)}
        {selected.slice(0, MAX_CHIPS).map((symbol) => (
          <Chip key={symbol} size="small" color="primary" label={symbol} onDelete={() => onRemove(symbol)} />
        ))}
        {selected.length > MAX_CHIPS && (
          <Typography variant="caption" color="text.secondary">+{selected.length - MAX_CHIPS} more</Typography>
        )}
        {selected.length > 0 && <Button size="small" onClick={onClear}>Clear</Button>}
        {selected.length === 0 && (
          <Typography variant="caption" color="text.secondary">Tick coins in the table to add them.</Typography>
        )}
      </Box>

      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 1 }}>
        {PRESETS.map(({ label, days }) => {
          const active = startDate === daysAgo(days) && endDate === isoDay(new Date());
          return (
            <Chip key={label} label={label} color={active ? 'primary' : 'default'} variant={active ? 'filled' : 'outlined'}
              aria-pressed={active}
              onClick={() => {
                setStartDate(daysAgo(days));
                setEndDate(isoDay(new Date()));
              }} />
          );
        })}
        {dateField('Start Date', startDate, setStartDate)}
        {dateField('End Date', endDate, setEndDate)}
        <ToggleButtonGroup size="small" exclusive value={timeframe} onChange={(e, value) => value && setTimeframe(value)}
          aria-label="Timeframe">
          {Object.keys(TIMEFRAME_MINUTES).map((value) => (
            <ToggleButton key={value} value={value} sx={{ minWidth: 52, textTransform: 'none' }}>{value}</ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 2 }}>
        {timeframe === '1m'
          ? 'One-minute candles are the timeframe of the paper, and the only one the research store accepts.'
          : `${timeframe} candles are saved as CSV only: the research store and the lag analysis need one-minute candles.`}
      </Typography>

      <Button fullWidth variant="contained" size="large" disabled={!ready}
        onClick={() => onDownload({ startDate, endDate, timeframe, perFile })}
        startIcon={progress ? <CircularProgress size={20} color="inherit" /> : <DownloadIcon />}>
        {progress
          ? `Downloading ${progress.current} (${progress.done + 1} of ${progress.total})`
          : files === 0
            ? 'Select coins to download'
            : `Download ${files} file${files === 1 ? '' : 's'}${perFile ? ` · about ${(perFile * files).toLocaleString()} candles` : ''}`}
      </Button>
      {progress && (
        <LinearProgress variant="determinate" value={(progress.done / progress.total) * 100} sx={{ mt: 1, height: 6, borderRadius: 3 }} />
      )}
    </>
  );
}

export default DownloadControls;
