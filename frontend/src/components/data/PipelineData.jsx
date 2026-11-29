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
const PRESETS = [{ label: '6 months', days: 182 }, { label: '1 year', days: 365 }, { label: '2 years', days: 730 }];
const SECONDS_PER_FILE = 1.7;     // one coin-month from the Binance archive, four at a time
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);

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
  if (!options) return <SectionCard title="Bars for the four steps"><Loading /></SectionCard>;

  const end = isoDay(Date.now() - DAY_MS);
  const start = isoDay(Date.now() - span * DAY_MS);
  const files = (chosen.length + 1) * Math.ceil(span / 30.4);
  const minutes = Math.max(1, Math.round((files * SECONDS_PER_FILE) / 60));

  const download = async () => {
    setError('');
    try {
      const started = await api.startDownload({ symbols: [leader, ...chosen], start, end });
      setJobId(started.id);
      log(`Downloading one-minute bars for ${chosen.length + 1} coins, ${start} to ${end}`);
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
        <Typography variant="body2" color="text.secondary">
          {start} to {end}: about {files} monthly files, {minutes} minute{minutes === 1 ? '' : 's'}. Months already stored are skipped.
        </Typography>
      </Box>
      <Button variant="contained" onClick={download} disabled={busy || chosen.length === 0}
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
