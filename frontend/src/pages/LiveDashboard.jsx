import { useEffect, useMemo, useState } from 'react';
import {
  Alert, Box, Button, Checkbox, FormControl, FormControlLabel, Grid, InputLabel, MenuItem, Select, ToggleButton,
  ToggleButtonGroup, Typography,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import api from '../services/api';
import { useLiveSignals } from '../hooks/useLiveSignals';
import { usePipeline, usePipelineDocument } from '../hooks/usePipeline';
import { intFmt, pct, utcDateTime } from '../utils/format';
import { TF_SECONDS, entryText, idTime } from '../utils/pipeline';
import Loading from '../components/common/Loading';
import PageHeader from '../components/common/PageHeader';
import SectionCard from '../components/common/SectionCard';
import SectionTitle from '../components/common/SectionTitle';
import TradeDesk from '../components/desk/TradeDesk';
import ContextStrip from '../components/pipeline/ContextStrip';
import ImpactBoard from '../components/pipeline/ImpactBoard';
import ImpactMonitor from '../components/pipeline/ImpactMonitor';
import SignalCard from '../components/pipeline/SignalCard';
import SignalPlan from '../components/pipeline/SignalPlan';
import SignalTable from '../components/pipeline/SignalTable';
import { Trail } from '../components/pipeline/shared';

const CLOCK_MS = 15000;
const running = (signal) => signal.state === 'new' || signal.state === 'open';

function Signals({ connected, onNavigate, onContext }) {
  const { lists, ready, chain, selected, select } = usePipeline();
  const strategies = lists.strategy;
  const { document: strategy, error: loadError } = usePipelineDocument('strategy', selected.strategy);
  const [off, setOff] = useState([]);                 // timeframes switched off
  const [chosen, setChosen] = useState('');
  const [showAll, setShowAll] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), CLOCK_MS);
    return () => clearInterval(timer);
  }, []);

  const built = useMemo(() => (strategy ? strategy.items.filter((item) => item.status === 'ok') : []), [strategy]);
  const available = useMemo(
    () => Object.keys(TF_SECONDS).filter((tf) => tf !== '1s' && built.some((item) => item.timeframe === tf)), [built]
  );
  const watched = available.filter((tf) => !off.includes(tf));
  // timeframes that were studied and trained but have no pattern in this strategy: they cannot give a signal here
  const missing = (chain.training?.timeframes || []).filter((tf) => tf !== '1s' && !available.includes(tf));
  const { live, error, loading, refresh } = useLiveSignals(connected && watched.length ? selected.strategy : '', watched);

  const signals = live ? live.signals.filter((signal) => showAll || signal.passes) : [];
  const active = signals.filter(running);
  const earlier = signals.filter((signal) => !running(signal));
  const picked = signals.find((signal) => signal.id === chosen) || active[0] || null;
  const itemOf = (signal) => signal && built.find((item) => item.timeframe === signal.timeframe && item.pattern === signal.pattern);
  const paid = built.filter((item) => item.edge);
  const best = [...built].filter((item) => item.oos.n > 0).sort((a, b) => (b.oos.t_stat || 0) - (a.oos.t_stat || 0))[0];

  if (strategies && strategies.length === 0) {
    return (
      <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => onNavigate('/backtest')}>Open Backtest</Button>}>
        There is no strategy to watch yet. The live signals come from a strategy built in the Backtest tab: run a
        study, train on it, then build a strategy from the patterns you choose.
      </Alert>
    );
  }
  if (!strategies) return <Loading py={4} />;

  return (
    <>
      <Trail current="live" onNavigate={onNavigate} />

      <SectionCard>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2 }}>
          <FormControl size="small" sx={{ minWidth: { xs: '100%', sm: 380 }, maxWidth: '100%' }}>
            <InputLabel id="live-strategy">Strategy</InputLabel>
            <Select labelId="live-strategy" label="Strategy" value={selected.strategy || ''}
              onChange={(e) => { select('strategy', e.target.value); setOff([]); setChosen(''); }}>
              {strategies.map((item) => (
                <MenuItem key={item.id} value={item.id}>
                  {item.name ? `${item.name} · ` : ''}{idTime(item.id)} · {(item.timeframes || []).join(', ')} · {item.built} patterns · {item.edges} with a tested edge
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <Box>
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.25 }}>Timeframes watched</Typography>
            <ToggleButtonGroup size="small" value={watched} aria-label="Timeframes watched"
              onChange={(event, value) => value.length && setOff(available.filter((tf) => !value.includes(tf)))}>
              {available.map((tf) => (
                <ToggleButton key={tf} value={tf} sx={{ minWidth: 52, textTransform: 'none' }}>{tf}</ToggleButton>
              ))}
            </ToggleButtonGroup>
          </Box>
          <Box sx={{ flexGrow: 1 }} />
          <Typography variant="caption" color="text.secondary">
            {live ? `Read ${utcDateTime(live.now_ms)} · refreshes every 20 s` : ''}
          </Typography>
          <Button variant="outlined" startIcon={<RefreshIcon />} onClick={refresh}>Refresh</Button>
        </Box>
        {ready && !selected.strategy && (
          <Alert severity="info" sx={{ mt: 2 }}
            action={<Button color="inherit" size="small" onClick={() => onNavigate('/backtest')}>Open Backtest</Button>}>
            {chain.training
              ? `No strategy has been built from the training in view (${idTime(chain.training.id)}) yet, so there is nothing to watch for it. Build one in the Backtest tab, or choose another strategy above.`
              : 'Choose a strategy above to watch its signals.'}
          </Alert>
        )}
        {strategy && built.length > 0 && missing.length > 0 && (
          <Alert severity="info" sx={{ mt: 2 }}
            action={<Button color="inherit" size="small" onClick={() => onNavigate('/backtest')}>Open Backtest</Button>}>
            This strategy has patterns on {available.join(', ')} bars only. Its training also covers {missing.join(', ')} bars,
            but no pattern of {missing.length === 1 ? 'that timeframe' : 'those timeframes'} was built, so
            {missing.length === 1 ? ' it is' : ' they are'} not watched here. Build a strategy with patterns on them to see their signals.
          </Alert>
        )}
        {strategy && built.length > 0 && (
          <Alert severity={paid.length ? 'success' : 'warning'} sx={{ mt: 2 }}
            action={<Button color="inherit" size="small" onClick={() => onNavigate('/backtest')}>Open its backtest</Button>}>
            {paid.length
              ? `${paid.length} of this strategy's ${built.length} patterns have a tested edge; their signals are marked.`
              : `None of this strategy's ${built.length} patterns has a tested edge. The signals below show what it would do; ${best ? `on months not seen, the best pattern made ${pct(best.oos.net, 2)} a trade after costs` : 'in the test no month was worth trading any of them'}. Read them as a monitor, not as recommendations.`}
          </Alert>
        )}
        {strategy && built.some((item) => item.timeframe === '1s') && (
          <Alert severity="info" sx={{ mt: 2 }}
            action={<Button color="inherit" size="small" onClick={() => onNavigate('/backtest')}>Open its backtest</Button>}>
            The 1-second patterns of this strategy are not watched here. A signal on a one-second bar is over before
            a screen that asks the exchange every twenty seconds can show it: it needs a program on a streaming
            price feed. What those patterns did is in the Backtest tab.
            {available.length === 0 && ' This strategy has no other timeframe, so there is nothing to watch.'}
          </Alert>
        )}
        {strategy && built.length === 0 && (
          <Alert severity="warning" sx={{ mt: 2 }}>No pattern of this strategy could be built, so it has nothing to watch.</Alert>
        )}
        {(error || loadError) && <Alert severity="error" sx={{ mt: 2 }}>{error || loadError}</Alert>}
        {live && Object.entries(live.errors || {}).map(([tf, message]) => (
          <Alert severity="warning" sx={{ mt: 2 }} key={tf}>{tf} bars could not be read: {message}</Alert>
        ))}
      </SectionCard>

      {loading && <Loading py={4} />}
      {live && (
        <>
          <ImpactMonitor timeframes={live.timeframes} leader={live.leader} now={now} />
          <ContextStrip connected={connected} onOpen={onContext} />

          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mb: 1.5 }}>
            <Typography variant="h6" component="h2">Signals now ({active.length})</Typography>
            <FormControlLabel sx={{ ml: 'auto' }}
              control={<Checkbox size="small" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />}
              label="Also show cases the strategy passes on (below the model’s bar)" />
          </Box>
          {active.length === 0 ? (
            <Alert severity="info" sx={{ mb: 3 }}>
              No signal is running. One appears when a {live.leader} bar reaches the impact threshold and a coin shows
              one of the strategy&apos;s patterns in that bar. Most bars are quiet: standing aside is the normal state.
            </Alert>
          ) : (
            <Grid container spacing={2} sx={{ mb: 3 }}>
              {active.map((signal) => (
                <Grid item xs={12} sm={6} md={4} lg={3} key={signal.id}>
                  <SignalCard signal={signal} now={now} selected={picked?.id === signal.id} onSelect={setChosen} />
                </Grid>
              ))}
            </Grid>
          )}

          <SignalPlan signal={picked} item={itemOf(picked)} weights={strategy?.settings.ladder.weights || [0.5, 0.25, 0.25]}
            costBps={live.strategy.cost_bps} />

          <ImpactBoard timeframes={live.timeframes} leader={live.leader} />

          <SectionCard title="Earlier signals"
            subtitle={`Signals of the last 96 bars of each timeframe, followed bar by bar as the backtest traded them: entered ${entryText(strategy?.settings)}, one trade of a pattern per coin at a time. A stop and a target touched in the same bar count as the stop.`}>
            {live.recent.closed > 0 && (
              <Typography variant="body2" sx={{ mb: 1.5 }}>
                {intFmt(live.recent.closed)} have finished: {intFmt(live.recent.wins)} made money, {pct(live.recent.net, 2)} a
                trade after costs on average. A few dozen trades prove nothing either way; the strategy&apos;s result
                in the Backtest tab is the measure.
              </Typography>
            )}
            <SignalTable signals={earlier} selectedId={picked?.id} onSelect={setChosen} />
          </SectionCard>
        </>
      )}

    </>
  );
}

/**
 * Step 5: the chosen strategy read on the bars that have just closed, and the market around it.
 * Everything here is analysis: nothing places orders.
 */
function LiveDashboard({ connected, onNavigate }) {
  const [view, setView] = useState('signals');
  return (
    <>
      <PageHeader title="Live Dashboard">
        Choose a strategy built in the <strong>Backtest</strong> tab. When Bitcoin makes an impact, each
        coin that shows one of the strategy&apos;s patterns gets a <strong>BUY</strong> or <strong>SELL</strong> with
        the chance the test puts on it, an entry, a stop and three targets. <strong>Market context</strong> holds the
        backdrop, the event calendar and the longer-horizon forecasts. Nothing here places orders.
      </PageHeader>
      {!connected && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          The backend is not reachable at {api.baseUrl}. Start it with <code>python main.py</code> in the backend folder.
        </Alert>
      )}
      <ToggleButtonGroup exclusive size="small" value={view} onChange={(event, value) => value && setView(value)}
        aria-label="View" sx={{ mb: 3 }}>
        <ToggleButton value="signals" sx={{ textTransform: 'none', px: 2 }}>Signals</ToggleButton>
        <ToggleButton value="context" sx={{ textTransform: 'none', px: 2 }}>Market context</ToggleButton>
      </ToggleButtonGroup>
      {view === 'signals' && connected && <Signals connected={connected} onNavigate={onNavigate} onContext={() => setView('context')} />}
      {view === 'context' && (
        <>
          <SectionTitle title="Market context and longer-horizon forecasts"
            note="A separate model on hourly bars: where the market stands, which events are ahead, and for each coin the chance that it is higher in 4 hours, a day or three days. It is not built from your study, training and strategy; use it as the background to their signals." />
          <Box sx={{ mt: 2 }}><TradeDesk connected={connected} /></Box>
        </>
      )}
    </>
  );
}

export default LiveDashboard;
