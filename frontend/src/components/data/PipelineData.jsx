import { useEffect, useMemo, useState } from 'react';
import { Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, TableCell, TableRow, TextField, Typography } from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import CloudDownloadIcon from '@mui/icons-material/CloudDownload';
import RefreshIcon from '@mui/icons-material/Refresh';
import api from '../../services/api';
import { useJob, findActiveJob } from '../../hooks/useJob';
import { useMarketUniverse } from '../../hooks/useMarketUniverse';
import { usePipeline } from '../../hooks/usePipeline';
import { intFmt, utcDateTime } from '../../utils/format';
import { TIERS, rankedCoins, tierCounts } from '../../utils/market';
import DataTable from '../common/DataTable';
import JobProgress from '../common/JobProgress';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import MarketTable from './MarketTable';

const DAY_MS = 86400000;
const MAX = 'max';
const PRESETS = [{ label: '6 months', days: 182 }, { label: '1 year', days: 365 }, { label: '2 years', days: 730 },
  { label: '4 years', days: 1461 }, { label: 'Max: since each coin was listed', days: MAX }];
const SECONDS_PER_FILE = 1.2;     // one coin-month from the Binance archive, four at a time
const MB_PER_FILE = 1.2;          // one coin-month on disk
const EARLIEST = '2017-01-01';    // before Binance's first USDT pairs
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);
const monthsBetween = (from, to) => Math.max(1, Math.round((new Date(to) - new Date(from)) / (30.44 * DAY_MS)));

const TITLE = 'Download price history';
const MAX_CHIPS = 40;             // more chosen coins than this are counted, not listed, until the field is opened
const UNRANKED = 'Not in today’s ranking';
const tierGroup = (coin) => (coin ? `${TIERS[coin.tier].label} liquidity: ${TIERS[coin.tier].range}` : UNRANKED);

/**
 * Step 1, the only download steps 2 to 5 need: choose coins and how far back, and their one-minute
 * bars are fetched from the Binance public archive. The Analysis tab studies what is stored here.
 * The coins are chosen from Binance's own ranking: every coin trading now, with its liquidity tier.
 */
function PipelineData({ onAddLog }) {
  const { options, refreshOptions } = usePipeline();
  const [coins, setCoins] = useState(null);
  const [days, setDays] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [error, setError] = useState('');
  const [listings, setListings] = useState({});
  const [doomed, setDoomed] = useState([]);          // stored coins ticked for deletion
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  const deleteStored = async () => {
    setDeleting(true);
    setError('');
    try {
      const out = await api.pipelineDeleteStored(doomed);
      const gone = out.removed.filter((item) => item.months > 0).map((item) => item.symbol);
      log(`Deleted the stored bars of ${gone.join(', ') || 'nothing'} (${out.freed_mb} MB freed)`, 'success');
      setDoomed([]);
      setConfirming(false);
      refreshOptions();
    } catch (e) {
      setError(e.message);
    } finally {
      setDeleting(false);
    }
  };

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

  // every coin but the leader, by today's liquidity: ETH leads the paper's screen, here it is a coin to study
  const market = useMarketUniverse();
  const ranked = useMemo(() => rankedCoins(market.universe, leader), [market.universe, leader]);
  const liquidity = useMemo(() => new Map(ranked.map((coin) => [coin.symbol, coin])), [ranked]);
  const tiers = useMemo(() => tierCounts(ranked), [ranked]);
  // the field offers the whole ranking, then the coins that are stored but no longer ranked
  const offered = useMemo(
    () => [...ranked.map((coin) => coin.symbol), ...known.filter((symbol) => !liquidity.has(symbol))],
    [ranked, liquidity, known]
  );
  const pick = (picked, checked) =>
    setCoins(checked ? [...new Set([...chosen, ...picked])] : chosen.filter((symbol) => !picked.includes(symbol)));

  // "Max" needs each coin's first day on Binance; they are asked for once and kept
  useEffect(() => {
    if (span !== MAX || missingListings.length === 0) return;
    api.pipelineListings(missingListings)
      .then((data) => setListings((current) => ({ ...current, ...data.listings })))
      .catch((e) => setError(e.message));
  }, [span, missingListings.join(',')]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (!options) return <SectionCard title={TITLE}><Loading /></SectionCard>;
  const sizeOf = (symbol) => options.stored.find((row) => row.symbol === symbol)?.size_mb || 0;
  const totalMb = options.stored.reduce((total, row) => total + (row.size_mb || 0), 0);
  const doomedMb = doomed.reduce((total, symbol) => total + sizeOf(symbol), 0);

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
      title={TITLE}
      subtitle={`One-minute bars of ${leader} and the coins you want to study, from the Binance public archive (checksums verified). The Analysis, Training and Backtest tabs use them as they are (1m) and build their 5-minute to 1-hour bars from them.`}
    >
      <Autocomplete multiple freeSolo size="small" options={offered} value={chosen} sx={{ mb: 2 }} limitTags={MAX_CHIPS}
        groupBy={ranked.length ? (symbol) => tierGroup(liquidity.get(symbol)) : undefined}
        onChange={(event, value) => setCoins([...new Set(value.map((v) => v.trim().toUpperCase()).filter((v) => v && v !== leader))])}
        renderTags={(value, getTagProps) => value.map((coin, index) => {
          const { key, ...tag } = getTagProps({ index });
          const tier = liquidity.get(coin)?.tier;
          return <Chip key={key} size="small" label={tier ? `${coin} · ${TIERS[tier].label}` : coin} {...tag} />;
        })}
        renderInput={(params) => (
          <TextField {...params} label={`Coins (${leader} is always included)`}
            helperText="Tick coins in the table below, or type a symbol and press Enter. Each coin shows its liquidity tier on Binance today." />
        )} />

      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>
        <Typography variant="subtitle2">Every coin on Binance, by liquidity</Typography>
        <Button size="small" startIcon={<RefreshIcon />} onClick={market.reload} disabled={market.loading}
          sx={{ ml: 'auto', textTransform: 'none' }}>
          Refresh
        </Button>
      </Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {market.universe && `The ${ranked.length} coins trading against USDT, from Binance’s 24-hour figures of ${utcDateTime(market.universe.as_of_ms)}. `}
        High, Mid and Low show one liquidity tier at a time; a tick adds the coin to the download.
      </Typography>
      {market.error && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Could not load the coins from Binance: {market.error}. A coin can still be typed in the field above.
        </Alert>
      )}
      {!market.universe && market.loading && <Loading />}
      {market.universe && (
        // while refreshing, the previous numbers stay in place
        <Box sx={{ mb: 3, opacity: market.loading ? 0.5 : 1, transition: 'opacity 0.2s' }}>
          <MarketTable liquidityOnly rows={ranked} tiers={tiers} selected={chosen} onSelect={pick} maxHeight={440} />
        </Box>
      )}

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

      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, mt: 3 }}>
        <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>What is stored</Typography>
        {options.stored.length > 0 && (
          <Typography variant="body2" color="text.secondary">
            {options.stored.length} coins · {totalMb >= 1000 ? `${(totalMb / 1000).toFixed(1)} GB` : `${Math.round(totalMb)} MB`} on disk
          </Typography>
        )}
        <Button size="small" color="error" startIcon={<DeleteIcon />} disabled={doomed.length === 0 || busy || deleting}
          onClick={() => setConfirming(true)}>
          Delete {doomed.length ? `${doomed.length} ` : ''}selected
        </Button>
      </Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        Every coin that has one-minute bars stored, including those the paper study downloaded. The Analysis tab
        can study any of them. Tick coins to delete their bars.
      </Typography>
      {confirming && doomed.length > 0 && (
        <Alert severity="warning" sx={{ mb: 1.5 }}
          action={(
            <>
              <Button color="inherit" size="small" onClick={deleteStored} disabled={deleting}
                startIcon={deleting ? <CircularProgress size={14} color="inherit" /> : <DeleteIcon />}>Delete</Button>
              <Button color="inherit" size="small" onClick={() => setConfirming(false)} disabled={deleting}>Keep</Button>
            </>
          )}>
          Delete the stored one-minute bars of {doomed.join(', ')} ({doomedMb >= 1000 ? `${(doomedMb / 1000).toFixed(1)} GB` : `${Math.round(doomedMb)} MB`})?
          {doomed.includes(leader) && ` Without ${leader}, no study can run until it is downloaded again.`}
          {' '}Saved studies, trainings and strategies stay; a new study, training or backtest of these coins needs
          them downloaded again.
        </Alert>
      )}
      {options.stored.length === 0 ? (
        <Typography variant="body2" color="text.secondary">Nothing is stored yet.</Typography>
      ) : (
        <DataTable columns={[{ label: '', align: 'left' }, { label: 'Coin', align: 'left' },
          ranked.length > 0 && { label: 'Liquidity today', align: 'left' },
          { label: 'From', align: 'left' }, { label: 'To', align: 'left' }, 'Months', 'One-minute bars', 'On disk']}
          maxHeight={360}>
          {options.stored.map((row) => (
            <TableRow key={row.symbol} hover selected={doomed.includes(row.symbol)} sx={{ cursor: 'pointer' }}
              onClick={() => { setConfirming(false); setDoomed((current) => (current.includes(row.symbol)
                ? current.filter((s) => s !== row.symbol) : [...current, row.symbol])); }}>
              <TableCell padding="checkbox">
                <Checkbox size="small" checked={doomed.includes(row.symbol)} inputProps={{ 'aria-label': `Select ${row.symbol} for deletion` }} />
              </TableCell>
              <TableCell>{row.symbol}{row.symbol === leader ? ' (leader)' : ''}</TableCell>
              {ranked.length > 0 && (
                <TableCell>
                  {liquidity.has(row.symbol) ? `${TIERS[liquidity.get(row.symbol).tier].label} · #${liquidity.get(row.symbol).rank}` : '–'}
                </TableCell>
              )}
              <TableCell>{row.first}</TableCell>
              <TableCell>{row.last}</TableCell>
              <TableCell align="right">{row.months}</TableCell>
              <TableCell align="right">{intFmt(row.bars)}</TableCell>
              <TableCell align="right">{row.size_mb === undefined ? '–' : `${row.size_mb} MB`}</TableCell>
            </TableRow>
          ))}
        </DataTable>
      )}
    </SectionCard>
  );
}

export default PipelineData;
