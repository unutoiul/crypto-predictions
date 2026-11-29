import { useEffect, useMemo, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Grid, Paper, Typography } from '@mui/material';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutline';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { useDesk } from '../../hooks/useDesk';
import { countdown } from '../../utils/format';
import { horizonLabel } from '../../utils/desk';
import JobProgress from '../common/JobProgress';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import BackdropPanel, { VERDICT } from './BackdropPanel';
import EventPanel, { SOON_MS, eventOutlook } from './EventPanel';
import ForecastPanel from './ForecastPanel';
import TrackRecord from './TrackRecord';
import TradePlanner from './TradePlanner';

const ICON = {
  good: <CheckCircleOutlineIcon color="success" />,
  caution: <ErrorOutlineIcon color="warning" />,
  neutral: <RemoveCircleOutlineIcon color="disabled" />,
};

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Coins whose forecast now sits in a group that paid in the test, per horizon. */
function signalsNow(forecast) {
  return forecast.horizons.flatMap((hours) => forecast.forecasts
    .filter((item) => item.horizons[String(hours)]?.status === 'edge')
    .map((item) => ({ symbol: item.symbol, hours, side: item.horizons[String(hours)].side })));
}

/** The three questions to answer before any entry, each with today's reading. */
function Checklist({ forecast, backdrop, events }) {
  const signals = signalsNow(forecast);
  const next = events?.upcoming[0];
  const soon = next && next.time_ms - events.now_ms < SOON_MS;
  const lines = [
    {
      question: 'Is there a tested edge right now?',
      state: signals.length ? 'good' : 'neutral',
      answer: signals.length
        ? `${signals.length} forecast${signals.length === 1 ? ' is' : 's are'} in a group that paid after costs: `
          + signals.slice(0, 6).map((s) => `${s.symbol} (${s.side}, ${horizonLabel(s.hours).toLowerCase()})`).join(', ')
          + (signals.length > 6 ? ', …' : '.')
        : 'No. No coin’s forecast is in a group that paid after costs. Standing aside is a position too.',
    },
    {
      question: 'Is the market helping?',
      state: !backdrop ? 'neutral' : backdrop.verdict === 'tailwinds' ? 'good' : backdrop.verdict === 'headwinds' ? 'caution' : 'neutral',
      answer: backdrop
        ? `${VERDICT[backdrop.verdict].label}: ${count(backdrop.tailwinds, 'tailwind')} and ${count(backdrop.headwinds, 'headwind')} among ${backdrop.gauges.length} gauges.`
        : 'Loading the market backdrop…',
    },
    {
      question: 'Is an event about to move prices?',
      state: !events ? 'neutral' : soon ? 'caution' : 'good',
      answer: !events ? 'Loading the calendar…'
        : !next ? 'Nothing is scheduled in the stored calendar.'
          : `${soon ? 'Yes' : 'Not within a day'}. Next in ${countdown(next.time_ms, events.now_ms)}: ${eventOutlook(next, events.studies)}`,
    },
  ];
  return (
    <Grid container spacing={2} sx={{ mb: 3 }}>
      {lines.map((line) => (
        <Grid item xs={12} md={4} key={line.question}>
          <Paper variant="outlined" sx={{ p: 2, height: '100%', display: 'flex', gap: 1.5 }}>
            <Box sx={{ pt: 0.25 }}>{ICON[line.state]}</Box>
            <Box>
              <Typography variant="subtitle2">{line.question}</Typography>
              <Typography variant="body2" color="text.secondary">{line.answer}</Typography>
            </Box>
          </Paper>
        </Grid>
      ))}
    </Grid>
  );
}

function SetUp({ desk, settings }) {
  return (
    <SectionCard
      title="Set up the trade desk"
      subtitle="The desk adds three things to this page: the market backdrop, the events ahead, and for every coin the probability that it is higher in a few hours or days, with a test of whether such forecasts have paid."
    >
      <Typography variant="body2" sx={{ mb: 2 }}>
        Setting it up downloads {Math.round((settings?.history_days || 1460) / 365)} years of hourly prices for Bitcoin,
        Ether and the {settings?.size || 35} most traded coins from Binance, tests the forecasts month by month on
        data the model had not seen, and saves the models. It takes about ten minutes and runs once; afterwards the
        page only tops up the latest hours.
      </Typography>
      <Button variant="contained" size="large" onClick={desk.setUp} disabled={desk.busy}
        startIcon={desk.busy ? <CircularProgress size={18} color="inherit" /> : <PlayArrowIcon />}>
        {desk.busy ? 'Working…' : 'Set up'}
      </Button>
      {desk.errors.train && <Alert severity="error" sx={{ mt: 2 }}>{desk.errors.train}</Alert>}
      <JobProgress job={desk.job} />
    </SectionCard>
  );
}

/** What to check before entering a trade: the market, the calendar, and whether a forecast has a tested edge. */
function TradeDesk({ connected }) {
  const desk = useDesk(connected);
  const { forecast, backdrop, events, errors } = desk;
  const ready = forecast?.status === 'ready';
  const [horizon, setHorizon] = useState(null);
  const [selected, setSelected] = useState('');

  // open on the horizon that has a tested edge, or else on one day
  const defaultHorizon = useMemo(() => {
    if (!ready) return null;
    const withEdge = forecast.horizons.find((hours) => forecast.validation[String(hours)].buckets.some((row) => row.edge));
    return withEdge || (forecast.horizons.includes(24) ? 24 : forecast.horizons[0]);
  }, [ready, forecast]);
  const shown = ready && forecast.horizons.includes(horizon) ? horizon : defaultHorizon;

  useEffect(() => {
    if (!ready || !shown) return;
    const key = String(shown);
    const known = forecast.forecasts.some((item) => item.symbol === selected && item.horizons[key]);
    if (!known) {
      const first = forecast.forecasts.filter((item) => item.horizons[key])
        .sort((a, b) => Math.abs(b.horizons[key].p_up - 0.5) - Math.abs(a.horizons[key].p_up - 0.5))[0];
      if (first) setSelected(first.symbol);
    }
  }, [ready, shown, forecast, selected]);

  if (!connected) return null;
  if (!forecast) {
    return errors.forecast
      ? <Alert severity="error" sx={{ mb: 3 }}>The trade desk could not be loaded: {errors.forecast}</Alert>
      : <Loading py={4} />;
  }
  if (!ready) return <SetUp desk={desk} settings={forecast.settings} />;

  const item = forecast.forecasts.find((f) => f.symbol === selected);

  return (
    <>
      <Checklist forecast={forecast} backdrop={backdrop} events={events} />
      {errors.forecast && <Alert severity="warning" sx={{ mb: 3 }}>The forecasts could not be refreshed: {errors.forecast}</Alert>}
      {desk.job && (desk.busy || desk.job.status === 'failed') && (
        <SectionCard title="Retraining"><JobProgress job={desk.job} /></SectionCard>
      )}
      <ForecastPanel forecast={forecast} horizon={shown} onHorizon={setHorizon} selected={selected} onSelect={setSelected}
        busy={desk.busy} onRetrain={desk.setUp} />
      <TradePlanner item={item} horizon={shown} forecast={forecast} />
      <BackdropPanel backdrop={backdrop} error={errors.backdrop} />
      <EventPanel events={events} error={errors.events} />
      <TrackRecord forecast={forecast} horizon={shown} />
    </>
  );
}

export default TradeDesk;
