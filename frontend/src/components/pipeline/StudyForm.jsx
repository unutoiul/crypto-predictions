import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert, Box, Button, Checkbox, Chip, CircularProgress, TableCell, TableRow, TextField, ToggleButton, ToggleButtonGroup,
  Typography,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { useMarketUniverse } from '../../hooks/useMarketUniverse';
import api from '../../services/api';
import { intFmt } from '../../utils/format';
import { TIERS, rankedCoins } from '../../utils/market';
import { TF_NAME } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import ImpactThreshold from './ImpactThreshold';

const DAY_MS = 86400000;
const PRESETS = [{ label: '6 months', days: 182 }, { label: '1 year', days: 365 }, { label: '2 years', days: 730 }];
const MEMORY_WARN_GB = 3;
const ONE_MINUTE_MAX_DAYS = 731;   // the backend refuses longer 1-minute studies
const ONE_SECOND_MAX_DAYS = 62;    // ... and longer 1-second studies
const BASES = [
  { value: '1m', label: 'One-minute bars', note: '1m, 5m, 10m and 15m timeframes, up to two years' },
  { value: '1s', label: 'One-second bars', note: 'the 1s timeframe and the longer ones with it, up to two months' },
];
const LIQUIDITY_HELP = {
  meaning: 'The coin’s rank by number of trades on Binance over the last 24 hours, and its tier: High is the 10 most traded, Mid ranks 11 to 50, Low the rest.',
  example: '“Low” at rank 312: one of the least traded coins, the kind that follows Bitcoin late.',
};
// when a trade is entered after the bar closes, in seconds: a whole number of the bars the study is built from
const ENTRY_DELAYS = {
  '1m': [{ seconds: 0, label: 'At the close' }, { seconds: 60, label: '1 minute after' }, { seconds: 120, label: '2 minutes after' }],
  '1s': [{ seconds: 0, label: 'At the close' }, { seconds: 1, label: '1 s after' }, { seconds: 2, label: '2 s after' },
    { seconds: 5, label: '5 s after' }, { seconds: 10, label: '10 s after' }, { seconds: 60, label: '1 minute after' }],
};
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);
const dayMs = (iso) => new Date(`${iso}T00:00:00Z`).getTime();
const latest = (days) => [...days].sort().at(-1);
const earliest = (days) => [...days].sort()[0];

/**
 * What a new study looks at, chosen from the price history that is already downloaded: which
 * coins, which stretch of their stored dates, which timeframes, when a trade is entered and how
 * large a Bitcoin move counts as an impact. Downloading happens in step 1 only.
 *
 * Each coin shows its liquidity tier on Binance today: the paper this app follows found that
 * the heavily traded coins answer Bitcoin within the minute and the least traded ones late.
 */
function StudyForm({ options, busy, onRun, onOpenDownload, base = '1m', onBase }) {
  const { leader } = options.defaults;
  const seconds = base === '1s';
  // the coins and dates to choose from are those of the store the study is built from
  const rows = (seconds ? options.stored_seconds : options.stored) || [];
  const maxDays = seconds ? (options.limits?.one_second_days ?? ONE_SECOND_MAX_DAYS) : null;
  const stored = useMemo(() => Object.fromEntries(rows.map((row) => [row.symbol, row])), [rows]);
  const available = useMemo(
    () => rows.filter((row) => row.symbol !== leader).sort((a, b) => a.symbol.localeCompare(b.symbol)),
    [rows, leader]
  );
  const baseChoice = onBase && (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mb: 2 }}>
      <ToggleButtonGroup size="small" exclusive value={base} aria-label="Bars the study is built from"
        onChange={(event, value) => value && onBase(value)}>
        {BASES.map((choice) => (
          <ToggleButton key={choice.value} value={choice.value} sx={{ px: 2, textTransform: 'none' }}>{choice.label}</ToggleButton>
        ))}
      </ToggleButtonGroup>
      <Typography variant="body2" color="text.secondary">{BASES.find((choice) => choice.value === base).note}</Typography>
    </Box>
  );
  const [coins, setCoins] = useState(() => {
    // one-second bars are downloaded coin by coin for a study: all of them are ticked to start with
    const suggested = seconds ? [] : options.defaults.coins.filter((coin) => stored[coin]);
    return suggested.length ? suggested : available.map((row) => row.symbol);
  });
  const chosenRows = [leader, ...coins].map((symbol) => stored[symbol]).filter(Boolean);
  const bounds = chosenRows.length
    ? { first: stored[leader]?.first || earliest(chosenRows.map((row) => row.first)), last: earliest(chosenRows.map((row) => row.last)) }
    : null;
  const [end, setEnd] = useState(() => bounds?.last || '');
  const [start, setStart] = useState(() => {
    if (!bounds) return '';
    const wanted = isoDay(dayMs(bounds.last) - ((seconds ? 31 : options.defaults.history_days) - 1) * DAY_MS);
    return wanted > bounds.first ? wanted : bounds.first;
  });
  const offered = options.timeframes.filter((tf) => seconds || tf !== '1s');
  const [timeframes, setTimeframes] = useState(
    () => (seconds ? ['1s', '1m'] : options.defaults.timeframes.filter((tf) => tf !== '1s'))
  );
  // on one-second bars most seconds barely move, so 2.5 times the usual move is reached all the time: start higher
  const [threshold, setThreshold] = useState(seconds ? Math.max(5, options.defaults.threshold) : options.defaults.threshold);
  const [delay, setDelay] = useState(seconds ? 1 : (options.defaults.delay_seconds ?? 60));
  const [cover, setCover] = useState(null);
  const market = useMarketUniverse();
  const liquidity = useMemo(
    () => new Map(rankedCoins(market.universe, leader).map((coin) => [coin.symbol, coin])), [market.universe, leader]
  );
  const ranked = liquidity.size > 0;
  // the paper's late followers are the least-traded coins: say so when none of them is in the study
  // (a coin that no longer trades has no tier today and is not counted as heavily traded)
  const noLowLiquidity = ranked && coins.length > 0
    && coins.every((coin) => ['high', 'mid'].includes(liquidity.get(coin)?.tier));

  const symbols = useMemo(() => [leader, ...coins], [leader, coins]);
  const validDates = Boolean(start && end && start < end);

  const check = useCallback(async () => {
    if (!validDates || coins.length === 0) {
      setCover(null);
      return;
    }
    try {
      setCover(await api.pipelineCoverage(symbols, start, end, base));
    } catch (e) {
      setCover(null);
    }
  }, [symbols, start, end, validDates, coins.length, base]);

  useEffect(() => {
    const timer = setTimeout(check, 350);       // wait for the typing to stop
    return () => clearTimeout(timer);
  }, [check]);

  if (!stored[leader] || available.length === 0) {
    return (
      <>
        {baseChoice}
        <Alert severity="info" action={onOpenDownload && (
          <Button color="inherit" size="small" endIcon={<ArrowForwardIcon />} onClick={onOpenDownload}>Data Download</Button>
        )}>
          {seconds
            ? `No one-second bars are downloaded yet${stored[leader] ? ` besides ${leader}` : ''}. In step 1, Data Download, choose “One-second bars” and download ${leader} and the coins you want to study for a month or two; they appear here to choose from.`
            : `No price history is downloaded yet${stored[leader] ? ` besides ${leader}` : ''}. Download ${leader} and the coins you want to study in step 1, Data Download; they appear here to choose from.`}
        </Alert>
      </>
    );
  }

  const toggle = (symbol) => setCoins((current) => (current.includes(symbol)
    ? current.filter((s) => s !== symbol) : [...current, symbol].sort()));
  const allChosen = coins.length === available.length;
  const useEverything = () => {
    if (!bounds) return;
    setStart(bounds.first);
    setEnd(bounds.last);
  };

  const months = validDates ? Math.max(1, Math.round((dayMs(end) - dayMs(start)) / (30.4 * DAY_MS))) : 0;
  // what a study keeps in memory: the minute path plus the inputs of the busiest timeframe, per coin and minute
  // measured: two years of 1-minute bars for 14 coins peaked at 2.3 GB
  const bytesPerMinute = seconds ? 60 * 50
    : timeframes.includes('1m') ? 160 : timeframes.includes('5m') ? 60 : timeframes.includes('15m') ? 30 : 20;
  const spanDays = validDates ? (dayMs(end) - dayMs(start)) / DAY_MS : 0;
  // too long for the bars it is built from: every second (or minute) of every coin is held in memory
  const oneMinuteTooLong = validDates && (seconds ? spanDays > maxDays : timeframes.includes('1m') && spanDays > ONE_MINUTE_MAX_DAYS);
  const memoryGb = validDates ? ((dayMs(end) - dayMs(start)) / 60000) * symbols.length * bytesPerMinute / 1e9 : 0;
  const share = (symbol) => cover?.coverage[symbol];
  const absent = cover ? symbols.filter((symbol) => !share(symbol) || share(symbol).bars === 0) : [];
  const partial = cover ? symbols.filter((symbol) => share(symbol)?.bars > 0 && share(symbol).coverage < 0.98) : [];
  const outside = validDates && bounds && (start < bounds.first || end > bounds.last);
  const canRun = !busy && validDates && coins.length > 0 && timeframes.length > 0 && cover && absent.length === 0
    && !oneMinuteTooLong;

  return (
    <>
      {baseChoice}
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, mb: 1 }}>
        <Typography variant="subtitle2">Downloaded {seconds ? 'one-second bars' : 'price history'}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
          {leader} is always included. Tick the coins to study ({coins.length} of {available.length}).
        </Typography>
        <Button size="small" onClick={() => setCoins(allChosen ? [] : available.map((row) => row.symbol))}>
          {allChosen ? 'None' : 'All'}
        </Button>
        {onOpenDownload && <Button size="small" onClick={onOpenDownload}>Download more</Button>}
      </Box>
      <DataTable columns={[{ label: '', align: 'left' }, { label: 'Coin', align: 'left' },
        ranked && { label: 'Liquidity today', align: 'left', help: LIQUIDITY_HELP }, { label: 'From', align: 'left' },
        { label: 'To', align: 'left' }, 'Months', seconds ? 'One-second bars' : 'One-minute bars']} maxHeight={300}>
        {[stored[leader], ...available].map((row) => {
          const isLeader = row.symbol === leader;
          const ticked = isLeader || coins.includes(row.symbol);
          return (
            <TableRow key={row.symbol} hover selected={ticked && !isLeader} onClick={() => !isLeader && toggle(row.symbol)}
              sx={{ cursor: isLeader ? 'default' : 'pointer' }}>
              <TableCell padding="checkbox">
                <Checkbox size="small" checked={ticked} disabled={isLeader}
                  inputProps={{ 'aria-label': isLeader ? `${row.symbol} is always included` : `Study ${row.symbol}` }} />
              </TableCell>
              <TableCell sx={{ fontWeight: 600 }}>
                {row.symbol}{isLeader && <Chip size="small" variant="outlined" label="leader" sx={{ ml: 1 }} />}
              </TableCell>
              {ranked && (
                <TableCell>
                  {liquidity.has(row.symbol) ? `${TIERS[liquidity.get(row.symbol).tier].label} · #${liquidity.get(row.symbol).rank}` : '–'}
                </TableCell>
              )}
              <TableCell>{row.first}</TableCell>
              <TableCell>{row.last}</TableCell>
              <TableCell align="right">{row.months}</TableCell>
              <TableCell align="right">{intFmt(row.bars)}</TableCell>
            </TableRow>
          );
        })}
      </DataTable>
      {noLowLiquidity && (
        <Alert severity="info" sx={{ mt: 1.5 }} action={onOpenDownload && (
          <Button color="inherit" size="small" endIcon={<ArrowForwardIcon />} onClick={onOpenDownload}>Data Download</Button>
        )}>
          Every ticked coin is in the High or Mid liquidity tier. The paper this app follows found that such coins
          answer Bitcoin inside the same minute; the coins that follow late are the least traded ones (rank 51 and
          below, most of all the bottom 50). To study the delay, download a few of those in Data Download and tick
          them here.
        </Alert>
      )}

      <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>Period</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5, mb: 1 }}>
        <TextField size="small" type="date" label="From" value={start} onChange={(e) => setStart(e.target.value)}
          InputLabelProps={{ shrink: true }} inputProps={{ min: bounds?.first, max: bounds?.last }} sx={{ width: 170 }} />
        <TextField size="small" type="date" label="To" value={end} onChange={(e) => setEnd(e.target.value)}
          InputLabelProps={{ shrink: true }} inputProps={{ min: bounds?.first, max: bounds?.last }} sx={{ width: 170 }} />
        {PRESETS.map(({ label, days }) => {
          const wanted = bounds ? isoDay(dayMs(bounds.last) - (days - 1) * DAY_MS) : '';
          const fits = bounds && wanted >= bounds.first;
          const active = fits && start === wanted && end === bounds.last;
          return (
            <Chip key={label} label={label} variant={active ? 'filled' : 'outlined'} color={active ? 'primary' : 'default'}
              aria-pressed={active} disabled={!fits} onClick={() => { setStart(wanted); setEnd(bounds.last); }} />
          );
        })}
        {bounds && (
          <Chip label={`Everything stored (${bounds.first} → ${bounds.last})`}
            variant={start === bounds.first && end === bounds.last ? 'filled' : 'outlined'}
            color={start === bounds.first && end === bounds.last ? 'primary' : 'default'} onClick={useEverything} />
        )}
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 2 }}>
        Only the dates stored for {leader} and the ticked coins can be chosen. A coin listed later than the start of the
        period simply joins the study from its first day.
      </Typography>

      <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 4, rowGap: 2, mb: 1 }}>
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>Timeframes</Typography>
          <ToggleButtonGroup size="small" value={timeframes} aria-label="Timeframes"
            onChange={(event, value) => value.length && setTimeframes(offered.filter((tf) => value.includes(tf) || (seconds && tf === '1s')))}>
            {offered.map((tf) => (
              <ToggleButton key={tf} value={tf} sx={{ minWidth: 56, textTransform: 'none' }} aria-label={`${TF_NAME[tf]} bars`}>{tf}</ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>Entry after the impact bar closes</Typography>
          <ToggleButtonGroup size="small" exclusive value={delay} aria-label="Entry after the impact bar closes"
            onChange={(event, value) => value !== null && setDelay(value)}>
            {ENTRY_DELAYS[base].map(({ seconds: after, label }) => (
              <ToggleButton key={after} value={after} sx={{ px: 1.5, textTransform: 'none' }}>{label}</ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 3, maxWidth: 900 }}>
        Every ticked timeframe is studied, trained and offered to the backtest{seconds ? '; 1s is always among them here' : ''}. The
        entry is where a trade starts in every later step: coins follow Bitcoin within seconds to a minute, so the later
        the entry, the less of the move is left. {seconds
          ? 'A second or two is what a program needs to see the bar and send an order.'
          : '“At the close” is what a program can do; a minute later is a person reading the Live Dashboard.'}
      </Typography>
      <ImpactThreshold value={threshold} onChange={setThreshold} leader={leader} coins={coins} start={start} end={end}
        timeframes={timeframes} ready={validDates && !oneMinuteTooLong} />

      {coins.length === 0 && <Alert severity="info" sx={{ mb: 2 }}>Tick at least one coin to study.</Alert>}
      {!validDates && <Alert severity="warning" sx={{ mb: 2 }}>The period must end after it starts.</Alert>}
      {outside && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          The period reaches outside what is stored ({bounds.first} to {bounds.last} for these coins); only the stored
          part is studied.
        </Alert>
      )}
      {oneMinuteTooLong && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {seconds
            ? `One-second bars keep every second of every coin in memory, so they can be studied over ${maxDays} days at most (this period is ${Math.round(spanDays)} days). Choose a shorter period.`
            : `1-minute bars keep every minute of every coin in memory, so they can be studied over two years at most (this period is ${months} months). Choose a shorter period, or leave 1m out to study longer ones.`}
        </Alert>
      )}
      {validDates && !oneMinuteTooLong && memoryGb > MEMORY_WARN_GB && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          This study would hold about {memoryGb.toFixed(1)} GB in memory ({seconds ? `${Math.round(spanDays)} days of one-second` : `${months} months of one-minute`} bars for{' '}
          {symbols.length} coins). That can make the computer or the server run out of memory. Choose a shorter period
          or fewer coins{seconds ? '' : `, or leave out the ${timeframes.includes('1m') ? '1-minute' : '5-minute'} bars, which take most of it`}.
        </Alert>
      )}
      {absent.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Nothing is stored for {absent.join(', ')} in this period. Untick {absent.length === 1 ? 'it' : 'them'}, or
          choose a period inside the dates listed above.
        </Alert>
      )}
      {absent.length === 0 && partial.length > 0 && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Part of the period only: {partial.map((symbol) => `${symbol} ${Math.round(share(symbol).coverage * 100)}%`).join(', ')}.
          The study uses what is there.
        </Alert>
      )}

      <Button variant="contained" size="large" disabled={!canRun}
        onClick={() => onRun({ coins, start, end, timeframes, threshold, delay_seconds: delay })}
        startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
        {busy ? 'Studying…' : 'Run the study'}
      </Button>
    </>
  );
}

export default StudyForm;
