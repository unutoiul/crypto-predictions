import { useState } from 'react';
import { Box, Tab, Tabs, Typography } from '@mui/material';
import PageHeader from '../components/common/PageHeader';
import MinuteSignals from '../components/paper/MinuteSignals';
import PaperData from '../components/paper/PaperData';
import Backtest from './Backtest';
import LagAnalysis from './LagAnalysis';
import Training from './Training';

// in working order: the data first, then what is done with it
const VIEWS = [
  { key: 'data', label: 'Data' },
  { key: 'analysis', label: 'Lag analysis' },
  { key: 'training', label: 'Training' },
  { key: 'backtest', label: 'Backtest' },
  { key: 'signals', label: 'One-minute signals' },
];

/** The view named in the address (/paper#backtest), if it is one of ours. */
const viewFromAddress = () => {
  const key = window.location.hash.slice(1);
  return VIEWS.some((item) => item.key === key) ? key : '';
};
let lastView = VIEWS[0].key;    // where the tab was left, so coming back from another tab returns there

/**
 * The one-minute lag strategy of Kurihara and Matsumoto (2026), rebuilt and tested as the paper
 * describes it. A study of its own, with its own data: it does not feed steps 1 to 5.
 */
function PaperStudy({ onAddLog, connected }) {
  const [view, setView] = useState(() => viewFromAddress() || lastView);
  const open = (key) => {
    lastView = key;
    setView(key);
    window.history.replaceState(window.history.state, '', `${window.location.pathname}#${key}`);
  };
  const openData = () => open('data');
  return (
    <>
      {/* each part below carries its own page title, so this introduction is plain text */}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        <strong>Paper study.</strong> The one-minute strategy of Kurihara and Matsumoto (2026) rebuilt as the paper
        describes it: the lag between Bitcoin and small coins minute by minute, an entry and a hold model per coin,
        and a backtest that shows where the published result holds and where realistic fills remove it. It stands
        apart from steps 1 to 5 and uses its own data, downloaded under <strong>Data</strong> below.
      </Typography>
      <Tabs value={view} onChange={(event, value) => open(value)} aria-label="Parts of the paper study"
        variant="scrollable" allowScrollButtonsMobile sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
        {VIEWS.map((item) => <Tab key={item.key} value={item.key} label={item.label} sx={{ textTransform: 'none' }} />)}
      </Tabs>
      <Box>
        {view === 'data' && <PaperData onAddLog={onAddLog} />}
        {view === 'analysis' && <LagAnalysis onAddLog={onAddLog} onOpenData={openData} />}
        {view === 'training' && <Training onAddLog={onAddLog} onOpenData={openData} />}
        {view === 'backtest' && <Backtest />}
        {view === 'signals' && (
          <>
            <PageHeader title="One-minute signals">
              The entry and hold models of a trained run, read live: what they say about the minute that is starting.
              The Backtest view shows why these are a monitor of the lead-lag effect and not trade signals.
            </PageHeader>
            <MinuteSignals connected={connected} onOpenTraining={() => open('training')} />
          </>
        )}
      </Box>
    </>
  );
}

export default PaperStudy;
